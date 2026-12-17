"""Database session and the tables every service carries: outbox, processed events, failed work, audit."""
from collections.abc import Iterator
from datetime import datetime

from sqlalchemy import JSON, DateTime, Integer, String, create_engine, func, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .config import get_settings
from .context import utcnow

TZ = DateTime(timezone=True)


class Base(DeclarativeBase):
    pass


class OutboxEvent(Base):
    __tablename__ = "outbox"
    event_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(60))
    payload: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(TZ)


class ProcessedEvent(Base):
    __tablename__ = "processed_events"
    event_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(60))
    processed_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)


class FailedWork(Base):
    """Failures that need follow-up; see the re-drive endpoint."""
    __tablename__ = "failed_work"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(40))
    reference: Mapped[str] = mapped_column(String(80))
    error_code: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(12), default="open", index=True)
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(TZ)


class AuditLog(Base):
    """Append-only; a database trigger rejects updates and deletes."""
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(TZ, default=utcnow, index=True)
    user_id: Mapped[str] = mapped_column(String(60))
    user_role: Mapped[str] = mapped_column(String(30))
    action: Mapped[str] = mapped_column(String(20))
    resource: Mapped[str] = mapped_column(String(40))
    resource_id: Mapped[str] = mapped_column(String(60))
    patient_id: Mapped[str | None] = mapped_column(String(40), index=True)
    purpose: Mapped[str] = mapped_column(String(80))
    source: Mapped[str] = mapped_column(String(60))
    outcome: Mapped[str] = mapped_column(String(10), default="ok")
    correlation_id: Mapped[str] = mapped_column(String(64))


AUDIT_TRIGGER = """
CREATE FUNCTION audit_is_append_only() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION 'audit_log is append-only'; END; $$ LANGUAGE plpgsql;
CREATE TRIGGER audit_append_only BEFORE UPDATE OR DELETE ON audit_log
FOR EACH ROW EXECUTE FUNCTION audit_is_append_only();
"""

_settings = get_settings()
engine = create_engine(
    _settings.database_url, pool_size=_settings.db_pool_size, max_overflow=5,
    pool_pre_ping=True, pool_timeout=10,
) if _settings.database_url.startswith("postgresql") else create_engine(_settings.database_url)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """One session per request. Endpoints commit explicitly; anything else is rolled back."""
    with SessionLocal() as session:
        yield session


def paginate(db: Session, query, page: int, size: int, to_dict) -> dict:
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    rows = db.scalars(query.offset((page - 1) * size).limit(size)).all()
    return {"items": [to_dict(r) for r in rows], "page": page, "size": size, "total": total}
