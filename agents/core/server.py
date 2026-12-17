"""Runs one agent as its own service with an A2A endpoint and an agent card. AGENT_NAME selects it."""
import asyncio
import importlib
import os

from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.apps import A2AStarletteApplication
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import AgentCapabilities, AgentCard, AgentSkill, DataPart, Message, Part, Role
from fastapi import FastAPI, Request

from agents.core.base import AgentTask, caller_token, llm_errors, run_agent
from common.auth import decode_token
from common.context import new_id
from common.errors import AppError, error_response, install_error_handlers
from common.logging import log, setup_logging
from common.middleware import CorrelationIdMiddleware
from common.telemetry import setup_telemetry, start_at_zero

NAME = os.environ["AGENT_NAME"]
module = importlib.import_module(f"agents.{NAME}.agent")


class Executor(AgentExecutor):
    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        payload = context.message.parts[0].root.data
        try:
            result = await asyncio.to_thread(run_agent, NAME, module.handle, AgentTask(**payload), caller_token.get())
            body = {"result": result.model_dump(mode="json")}
        except AppError as exc:
            body = {"error": {"status": exc.status, "code": exc.code, "message": exc.message}}
        except Exception as exc:
            log("agent.error", "ERROR", target=NAME, error_code="INTERNAL_ERROR",
                exc_info=(type(exc), exc, exc.__traceback__))
            body = {"error": {"status": 500, "code": "AGENT_FAILED", "message": "The assistant could not finish"}}
        event_queue.enqueue_event(Message(
            role=Role.agent, messageId=new_id("M"), contextId=context.context_id, taskId=context.task_id,
            parts=[Part(root=DataPart(data=body))]))

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        raise NotImplementedError("Agent runs are short and cannot be cancelled")


setup_logging()
card = AgentCard(
    name=NAME, description=module.DESCRIPTION, version="1.0.0",
    url=os.environ.get("A2A_PUBLIC_URL", f"http://{NAME.replace('_', '-')}-agent:8000/"),
    capabilities=AgentCapabilities(streaming=False), defaultInputModes=["application/json"],
    defaultOutputModes=["application/json"],
    skills=[AgentSkill(id=i, name=i.replace("_", " "), description=d, tags=[module.AUTONOMY])
            for i, d in module.SKILLS.items()])
app = FastAPI(title=f"{NAME}-agent", version="1.0.0", docs_url=None, openapi_url=None)
app.router.routes.extend(A2AStarletteApplication(
    agent_card=card, http_handler=DefaultRequestHandler(Executor(), InMemoryTaskStore())).routes())


@app.middleware("http")
async def authenticate(request: Request, call_next):
    """The card is public inside the network; running the agent needs a valid token."""
    if request.method == "POST":
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        try:
            claims = await asyncio.to_thread(decode_token, token)
        except AppError as exc:
            return error_response(exc.status, exc.code, exc.message)
        request.state.user_role = claims["role"]
        caller_token.set(token)
    return await call_next(request)


app.add_middleware(CorrelationIdMiddleware)
install_error_handlers(app)


@app.get("/health")
async def health():
    return {"status": "ok", "agent": NAME}


@app.get("/ready")
async def ready():
    missing = [k for k in ("AOAI_ENDPOINT", "SEARCH_ENDPOINT") if not os.environ.get(k)]
    if missing:
        raise AppError(503, "CONFIG_ERROR", "Configuration is missing", {k: "missing" for k in missing})
    return {"status": "ready"}


setup_telemetry(app)
start_at_zero(llm_errors, *({"code": c} for c in ("429", "timeout", "filter", "other")))
