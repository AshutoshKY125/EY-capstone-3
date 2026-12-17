"""The bill explanation hosted in Foundry Agent Service, for comparison with the self-hosted agent.

Foundry runs the model and the tool loop. The tool itself runs here, through the same MCP server and
with the same caller identity, so hosting the agent elsewhere does not widen what it can read.
"""
import json
import os
import time
from functools import lru_cache

from agents.core.base import CHAT_DEPLOYMENT, _usage, llm_tokens, use_tool
from common.errors import AppError
from common.logging import log
from common.telemetry import tracer

NAME = "billing_insurance"
AGENT_NAME = "ashu-capstone3-bill-explainer"
TIMEOUT_SECONDS = 60
INSTRUCTIONS = """You explain a hospital bill in plain language.
Call get_invoice with the invoice id you receive. Use only what it returns.
Copy every amount exactly as given, as "INR" and the number. Do not calculate new amounts.
Say what each group of items is for, then the total and the balance.
Do not comment on the patient's health. At most 120 words, no headings."""


def available() -> bool:
    return bool(os.environ.get("FOUNDRY_PROJECT_ENDPOINT"))


@lru_cache
def _client():
    from azure.ai.agents import AgentsClient
    from azure.identity import DefaultAzureCredential

    return AgentsClient(os.environ["FOUNDRY_PROJECT_ENDPOINT"], DefaultAzureCredential())


@lru_cache
def _agent_id() -> str:
    """Finds the hosted agent by name, or creates it on first use."""
    from azure.ai.agents.models import FunctionDefinition, FunctionToolDefinition

    for agent in _client().list_agents():
        if agent.name == AGENT_NAME:
            return agent.id
    tool = FunctionToolDefinition(function=FunctionDefinition(
        name="get_invoice", description="An invoice with its items, total and balance.",
        parameters={"type": "object", "properties": {"invoice_id": {"type": "string"}}, "required": ["invoice_id"]}))
    return _client().create_agent(model=CHAT_DEPLOYMENT, name=AGENT_NAME, instructions=INSTRUCTIONS, tools=[tool], temperature=0).id


def explain(invoice_id: str) -> str:
    from azure.ai.agents.models import MessageRole, SubmitToolOutputsAction, ToolOutput
    from azure.core.exceptions import AzureError

    thread = None
    with tracer.start_as_current_span("llm.call", attributes={"deployment": CHAT_DEPLOYMENT, "agent": NAME, "host": "foundry"}):
        try:
            client = _client()
            thread = client.threads.create()
            client.messages.create(thread.id, role="user", content=f"Explain invoice {invoice_id}.")
            run = client.runs.create(thread.id, agent_id=_agent_id())
            deadline = time.monotonic() + TIMEOUT_SECONDS
            while run.status in ("queued", "in_progress", "requires_action"):
                if time.monotonic() > deadline:
                    client.runs.cancel(thread.id, run.id)
                    raise AppError(503, "LLM_TIMEOUT", "The hosted agent took too long")
                if run.status == "requires_action" and isinstance(run.required_action, SubmitToolOutputsAction):
                    # Always this invoice, whatever id the model asks for.
                    outputs = [ToolOutput(tool_call_id=c.id, output=json.dumps(use_tool(NAME, "billing.get_invoice", invoice_id=invoice_id)))
                               for c in run.required_action.submit_tool_outputs.tool_calls]
                    run = client.runs.submit_tool_outputs(thread.id, run.id, tool_outputs=outputs)
                time.sleep(0.5)
                run = client.runs.get(thread.id, run.id)
            if run.status != "completed":
                log("foundry.run_failed", "ERROR", target=AGENT_NAME, status=str(run.status), error_code="LLM_UNAVAILABLE")
                raise AppError(503, "LLM_UNAVAILABLE", "The hosted agent is not available right now")
            answer = client.messages.get_last_message_text_by_role(thread.id, MessageRole.AGENT).text.value
        except AzureError as exc:
            log("foundry.call_failed", "ERROR", target=AGENT_NAME, error_code="LLM_UNAVAILABLE",
                exc_info=(type(exc), exc, exc.__traceback__))
            raise AppError(503, "LLM_UNAVAILABLE", "The hosted agent is not available right now") from exc
        finally:
            if thread is not None:  # no conversation is kept outside this platform
                try:
                    _client().threads.delete(thread.id)
                except AzureError:
                    log("foundry.cleanup_failed", "WARNING", target=AGENT_NAME)
    if run.usage and (current := _usage.get()) is not None:
        current["tokens_in"] += run.usage.prompt_tokens
        current["tokens_out"] += run.usage.completion_tokens
        llm_tokens.add(run.usage.prompt_tokens, {"deployment": CHAT_DEPLOYMENT, "kind": "in", "agent": NAME})
        llm_tokens.add(run.usage.completion_tokens, {"deployment": CHAT_DEPLOYMENT, "kind": "out", "agent": NAME})
    return answer
