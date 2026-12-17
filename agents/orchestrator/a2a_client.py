"""Finds an agent through its card and delegates a task to it over A2A."""
import asyncio
import os
import time

import httpx
from a2a.client import A2ACardResolver, A2AClient
from a2a.types import DataPart, Message, MessageSendParams, Part, Role, SendMessageRequest
from sqlalchemy import func, select

from agents.core.base import AgentResult, AgentTask, caller_token
from agents.orchestrator.models import AgentRun
from common.context import correlation_id, new_id, utcnow
from common.db import SessionLocal
from common.errors import AppError
from common.logging import log
from common.telemetry import meter

DAILY_BUDGET = int(os.environ.get("DAILY_TOKEN_BUDGET", "400000"))
tokens_today = meter.create_gauge("sh.agent.tokens_today")
AGENT_FOR = {
    "appointment": "concierge", "faq": "concierge", "triage": "triage",
    "encounter_summary": "clinical_docs", "discharge_summary": "clinical_docs",
    "explain_result": "lab_results", "critical_alert": "lab_results", "medication_check": "pharmacy_safety",
    "explain_bill": "billing_insurance", "claim_precheck": "billing_insurance", "operations_brief": "operations"}
_cards: dict[str, object] = {}


def delegate(task: AgentTask) -> AgentResult:
    agent = AGENT_FOR[task.intent]
    with SessionLocal() as db:
        start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        used = db.scalar(select(func.coalesce(func.sum(AgentRun.tokens_in + AgentRun.tokens_out), 0)).where(
            AgentRun.agent == agent, AgentRun.at >= start))
    # From the database, because a counter forgets what an agent used before a restart.
    tokens_today.set(used, {"agent": agent})
    if used >= DAILY_BUDGET:
        log("agent.budget_reached", "ERROR", target=agent, error_code="LLM_RATE_LIMIT")
        raise AppError(429, "LLM_RATE_LIMIT", "The assistant has reached its daily limit. Use the normal screens today")

    started, status, result = time.perf_counter(), "failed", None
    try:
        result = asyncio.run(_send(agent, task))
        status = "ok"
        return result
    except AppError as exc:
        status = "blocked" if exc.code == "GUARDRAIL_BLOCKED" else "failed"
        raise
    finally:
        with SessionLocal() as db:
            db.add(AgentRun(id=new_id("RUN"), agent=agent, intent=task.intent, status=status, user_role=task.role,
                            duration_ms=round((time.perf_counter() - started) * 1000),
                            tokens_in=result.tokens_in if result else 0, tokens_out=result.tokens_out if result else 0,
                            tools=result.tools if result else [], correlation_id=correlation_id.get(), at=utcnow()))
            db.commit()


async def _send(agent: str, task: AgentTask) -> AgentResult:
    base = os.environ.get(f"A2A_{agent.upper()}_URL", f"http://{agent.replace('_', '-')}-agent:8000")
    headers = {"authorization": f"Bearer {caller_token.get()}", "x-correlation-id": correlation_id.get()}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(75, connect=4), headers=headers) as http:
            if agent not in _cards:
                _cards[agent] = await A2ACardResolver(http, base).get_agent_card()
            response = await A2AClient(http, agent_card=_cards[agent]).send_message(SendMessageRequest(
                id=new_id("RPC"), params=MessageSendParams(message=Message(
                    role=Role.user, messageId=new_id("M"),
                    parts=[Part(root=DataPart(data=task.model_dump(mode="json")))]))))
    except Exception as exc:
        log("agent.unreachable", "ERROR", target=agent, error_code="DEP_UNAVAILABLE",
            exc_info=(type(exc), exc, exc.__traceback__))
        raise AppError(503, "DEP_UNAVAILABLE", "The assistant is not available right now. Try again in a minute") from exc
    answer = response.root
    if getattr(answer, "error", None):
        raise AppError(502, "AGENT_FAILED", "The assistant could not finish")
    body = answer.result.parts[0].root.data
    if error := body.get("error"):
        raise AppError(error["status"], error["code"], error["message"])
    return AgentResult(**body["result"])
