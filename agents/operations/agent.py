"""Operations: daily brief and surge warnings. Four queries run in parallel, then one step writes the brief."""
import operator
import re
from contextvars import copy_context
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from agents.core.base import AgentResult, AgentTask, structured, use_tool
from common.errors import AppError

NAME = "operations"
DESCRIPTION = "Writes the daily operations brief and surge warnings. Every figure comes from a query."
AUTONOMY = "L1 advisory"
SKILLS = {"operations_brief": "Occupancy, waits, no-show risk and stock, with surge warnings"}
QUERIES = {"occupancy": "operations.get_occupancy", "waiting": "operations.get_waiting_times",
           "stock": "operations.get_stock_alerts", "appointments": "operations.query_metrics"}
OCCUPANCY_LIMIT, WAIT_LIMIT, QUEUE_LIMIT, NO_SHOW_LIMIT = 85, 45, 10, 20

SYSTEM = """You write a short operations brief for the hospital administrator.
- Use only the data. Copy each figure exactly. Each point names the query it came from.
- Cover occupancy, waiting, no-show risk and stock. If a query is missing, say that its data is unavailable.
- The warnings in the data were set by fixed limits. Add one practical recommendation for each. Do not add warnings.
- No patient information and no clinical advice. One sentence per point, at most eight points.
- Put the most notable figures first and combine quiet wards or departments in one point. Write rates as percent."""


class Point(BaseModel):
    text: str
    query: str = Field(description="occupancy, waiting, stock or appointments")


class Brief(BaseModel):
    points: list[Point]
    recommendations: list[str]


class State(TypedDict):
    data: Annotated[dict[str, Any], operator.or_]
    warnings: list[str]
    brief: Brief


def surge_warnings(data: dict) -> list[str]:
    data = {k: v for k, v in data.items() if isinstance(v, list)}
    found = [f"{w['name']} is at {w['occupancy_percent']} percent occupancy" for w in data.get("occupancy") or []
             if w["occupancy_percent"] >= OCCUPANCY_LIMIT]
    for w in data.get("waiting") or []:
        name = w["department"].replace("_", " ").capitalize()
        if w["average_wait_minutes"] >= WAIT_LIMIT:
            found.append(f"{name} patients wait {w['average_wait_minutes']} minutes on average")
        if w["waiting_now"] >= QUEUE_LIMIT:
            found.append(f"{name} has {w['waiting_now']} patients waiting")
    found += [f"{a['department'].replace('_', ' ').capitalize()} has a no-show rate of {a['no_show_percent']} percent"
              for a in data.get("appointments") or [] if a["no_show_percent"] >= NO_SHOW_LIMIT]
    return found


def as_percent(rows: list[dict]) -> list[dict]:
    """The model copies figures, so it receives them in the form a reader expects."""
    names = {"ratio": "occupancy_percent", "no_show_rate": "no_show_percent"}
    return [{names.get(k, k): round(v * 100) if k in names else v for k, v in r.items()} for r in rows]


NOTHING = {"occupancy": "No wards are set up", "waiting": "No visits in the last 24 hours",
           "stock": "No medicine is below its reorder level", "appointments": "No appointments in the period"}


def fetch(key: str):
    def node(_: State) -> dict:
        try:
            rows = as_percent(use_tool(NAME, QUERIES[key]))
            # An empty answer means "nothing to report", which is not the same as missing data.
            return {"data": {key: rows or NOTHING[key]}}
        except AppError:
            return {"data": {key: None}}  # one failed query does not stop the brief
    return node


def write(state: State) -> dict:
    warnings = surge_warnings(state["data"])
    return {"warnings": warnings, "brief": structured(NAME, Brief, SYSTEM, {**state["data"], "warnings": warnings})}


graph = StateGraph(State)
graph.add_node("write", write)
for query in QUERIES:
    graph.add_node(query, fetch(query))
    graph.add_edge(START, query)
graph.add_edge(list(QUERIES), "write")
graph.add_edge("write", END)
brief_graph = graph.compile()


def numbers(value: Any) -> set[str]:
    return {f"{float(n):g}" for n in re.findall(r"\d+(?:\.\d+)?", str(value))}


def plain(key: str, rows: list[dict] | str) -> str:
    """States the facts of a query without the model, for a topic whose own point was removed."""
    if isinstance(rows, str):
        return f"{rows}."
    line = {"occupancy": lambda r: f"{r['name']} {r['occupied']} of {r['beds']} beds",
            "waiting": lambda r: f"{r['department'].replace('_', ' ')} {r['waiting_now']} waiting, {r['average_wait_minutes']} minutes on average",
            "stock": lambda r: f"{r['name']} {r['stock']} left",
            "appointments": lambda r: f"{r['department'].replace('_', ' ')} {r['booked_tomorrow']} tomorrow, {r['no_show_percent']} percent no-shows"}[key]
    title = {"occupancy": "Beds in use", "waiting": "Waiting", "stock": "Low stock", "appointments": "Appointments"}[key]
    return f"{title}: {'; '.join(map(line, rows))}."


def handle(task: AgentTask) -> AgentResult:
    state = copy_context().run(brief_graph.invoke, {"data": {}})
    data = state["data"]
    if all(v is None for v in data.values()):
        raise AppError(503, "DEP_UNAVAILABLE", "Operations data is not available right now")
    known = numbers(data) | numbers(state["warnings"])
    # A figure that no query returned removes the point.
    points = [p.model_dump() for p in state["brief"].points if p.query in QUERIES and numbers(p.text) <= known]
    covered = {p["query"] for p in points}
    points += [{"query": k, "text": plain(k, data[k])} for k in QUERIES if k not in covered and data.get(k) is not None]
    return AgentResult(
        agent=NAME, sources=[QUERIES[q] for q in sorted({p["query"] for p in points})],
        reply=" ".join(p["text"] for p in points) or "No notable figures today.",
        data={"points": points, "warnings": state["warnings"], "recommendations": state["brief"].recommendations,
              "unavailable": [k for k, v in data.items() if v is None]})
