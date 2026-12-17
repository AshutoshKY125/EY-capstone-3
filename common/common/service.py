"""Application factory: every service gets the same health checks, middleware and operations API."""
import asyncio
import json
from collections.abc import Awaitable, Callable, Iterable
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, Query
from sqlalchemy import select, text

from .audit import audit
from .auth import User, require
from .config import get_settings
from .context import utcnow
from .db import AuditLog, FailedWork, SessionLocal, engine, get_db, paginate
from .errors import AppError, conflict, install_error_handlers, not_found
from .events import EventConsumer, EventHandler, OutboxRelay
from .logging import log, setup_logging
from .middleware import CorrelationIdMiddleware
from .runtime import settle_memory
from .telemetry import auth_failures, setup_telemetry, start_at_zero
from .transport import make_transport


def create_app(name: str, routers: Iterable[APIRouter], handlers: dict[str, EventHandler] | None = None,
               workers: Iterable[Callable[[], Awaitable[None]]] = ()) -> FastAPI:
    state: dict = {"transport": None, "consumer": None}

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        transport = state["transport"] = make_transport()
        jobs = [w() for w in workers]
        if transport:
            jobs.append(OutboxRelay(transport).run())
            if handlers:
                jobs.append(EventConsumer(transport, name, handlers).run())
        tasks = [asyncio.create_task(j) for j in jobs]
        settle_memory()
        log("service.started")
        yield
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if transport:
            await transport.close()

    setup_logging()
    app = FastAPI(title=f"{name}-service", version="1.0.0", lifespan=lifespan)
    app.add_middleware(CorrelationIdMiddleware)
    install_error_handlers(app)

    @app.get("/health", tags=["health"])
    async def health():
        return {"status": "ok"}

    @app.get("/ready", tags=["health"])
    async def ready():
        checks = {"database": await _probe(asyncio.to_thread(_ping))}
        if state["transport"]:
            checks["broker"] = await _probe(state["transport"].check())
        if not all(checks.values()):
            raise AppError(503, "DEP_UNAVAILABLE", "A dependency is not available",
                           {k: "ok" if v else "down" for k, v in checks.items()})
        return {"status": "ready", "checks": {k: "ok" for k in checks}}

    for router in routers:
        app.include_router(router)
    app.include_router(_operations(name, handlers or {}))
    setup_telemetry(app, engine)
    start_at_zero(auth_failures, *({"reason": r, "service": get_settings().service_name}
                                   for r in ("forbidden", "invalid_token", "missing_token", "expired")))
    return app


async def _probe(check: Awaitable) -> bool:
    try:
        await asyncio.wait_for(check, 5)
        return True
    except Exception:
        return False


def _ping() -> None:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))


def _operations(name: str, handlers: dict[str, EventHandler]) -> APIRouter:
    router = APIRouter(prefix="/v1/ops", tags=["operations"])

    @router.get("/failed-work")
    def failed_work(status: str = "open", page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
                    user: User = Depends(require("ops", "R")), db=Depends(get_db)):
        return paginate(db, select(FailedWork).where(FailedWork.status == status)
                        .order_by(FailedWork.id.desc()), page, size, lambda f: {
            "id": f.id, "kind": f.kind, "reference": f.reference, "error_code": f.error_code,
            "status": f.status, "created_at": f.created_at, "can_redrive": bool(f.payload)})

    @router.post("/failed-work/{work_id}/redrive")
    def redrive(work_id: int, user: User = Depends(require("ops", "W")), db=Depends(get_db)):
        work = db.scalar(select(FailedWork).where(FailedWork.id == work_id).with_for_update())
        if work is None:
            raise not_found("Failed work item")
        if work.status != "open" or work.kind != "dead_letter" or not work.payload:
            raise conflict("This item cannot be replayed")
        result = EventConsumer(None, name, handlers).process(json.dumps(work.payload).encode())
        if result != "ack":
            raise AppError(502, "EVENT_DEAD_LETTER", "Replay failed; the item stays open")
        work.status, work.resolved_at = "resolved", utcnow()
        audit(db, user, "redrive", "failed_work", str(work_id), purpose="operations")
        db.commit()
        return {"id": work_id, "status": "resolved"}

    @router.get("/audit")
    def audit_records(patient_id: str | None = None, outcome: str | None = None,
                      page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
                      user: User = Depends(require("audit", "R")), db=Depends(get_db)):
        query = select(AuditLog).order_by(AuditLog.id.desc())
        if patient_id:
            query = query.where(AuditLog.patient_id == patient_id)
        if outcome:
            query = query.where(AuditLog.outcome == outcome)
        return paginate(db, query, page, size, lambda a: {
            c.name: getattr(a, c.name) for c in AuditLog.__table__.columns})

    return router


def record_failure(kind: str, reference: str, code: str) -> None:
    with SessionLocal() as db:
        db.add(FailedWork(kind=kind, reference=reference, error_code=code))
        db.commit()
