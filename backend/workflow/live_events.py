"""
What the browser is told while the graph is still running (the live reasoning trace).

  live_detail     a short, structured result of one node, built from the update the node just returned.
                  Ids and numbers only: the UI turns them into words in the parent's language.
  urgency_hint    the urgency level that may be shown before the answer is ready (see the safety note there).
  with_heartbeat  keeps the connection alive while a slow node (an LLM call) sends nothing.

Nothing here changes a decision: it only reads what the nodes produced.
"""

from __future__ import annotations

import asyncio
from contextlib import suppress
from typing import Any, AsyncIterator, Callable, Optional, TypeVar

T = TypeVar("T")

# Seconds of silence before an empty event is sent. Must stay well below the proxies' limits
# (CloudFront waits 30 s for the origin by default, and one node may take up to 30 s).
HEARTBEAT_SECONDS = 5.0

HEARTBEAT = object()      # yielded by with_heartbeat instead of an item


# A rule floor below these is not announced: "at least: self-care" says nothing and could reassure a parent too early.
FLOORS_TO_ANNOUNCE = ("emergency", "urgent", "soon")


def _floor(u: dict[str, Any]) -> Optional[str]:
    floor = (u.get("rule_result") or {}).get("floor_urgency")
    return floor if floor in FLOORS_TO_ANNOUNCE else None


# ---- result of one node ----------------------------------------------------------------------------------

def _safety_gate(u: dict[str, Any]) -> dict[str, Any]:
    return {"red_flag": bool((u.get("safety") or {}).get("triggered"))}


def _intake(u: dict[str, Any]) -> dict[str, Any]:
    findings = u.get("findings") or {}
    return {"age_days": u.get("age_days"),
            "present": sorted(c for c, s in findings.items() if s == "present"),
            "absent": sorted(c for c, s in findings.items() if s == "absent")}


def _interview(u: dict[str, Any]) -> dict[str, Any]:
    i = u.get("interview") or {}
    return {"round": i.get("round"), "questions": i.get("count") or 0, "stop": i.get("stop")}


def _triage_rules(u: dict[str, Any]) -> dict[str, Any]:
    r = u.get("rule_result") or {}
    return {"fired": len(r.get("fired") or []), "floor": _floor(u),
            "classifications": list(r.get("classifications") or [])}


def _evidence(u: dict[str, Any]) -> dict[str, Any]:
    chunks = u.get("evidence") or []
    return {"passages": len(chunks), "sources": sorted({str(c.get("source_authority")) for c in chunks if c.get("source_authority")})}


def _med_safety(u: dict[str, Any]) -> dict[str, Any]:
    return {"cautions": len(u.get("med_alerts") or [])}


def _decide(u: dict[str, Any]) -> dict[str, Any]:
    return {"conclusive": bool((u.get("final") or {}).get("urgency"))}


def _reasoner(u: dict[str, Any]) -> dict[str, Any]:
    r = u.get("reasoner") or {}
    return {"confidence": r.get("confidence"), "failed": bool(r.get("failed"))}


def _critic(u: dict[str, Any]) -> dict[str, Any]:
    return {"verdict": (u.get("critic") or {}).get("verdict")}


def _communicator(u: dict[str, Any]) -> dict[str, Any]:
    return {"delegated": bool(u.get("delegate"))}


# A node without an entry is still shown, with its name and time but no result line.
_DETAILS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "safety_gate": _safety_gate, "intake": _intake, "interview": _interview, "triage_rules": _triage_rules,
    "evidence": _evidence, "med_safety": _med_safety, "decide": _decide, "reasoner": _reasoner, "critic": _critic,
    "communicator": _communicator,
}


def live_detail(node: str, update: dict[str, Any]) -> Optional[dict[str, Any]]:
    fn = _DETAILS.get(node)
    return fn(update) if fn else None


def urgency_hint(node: str, update: dict[str, Any]) -> Optional[str]:
    """The level the UI may show as soon as this node is done.

    Safety: a level is only announced when nothing later can raise it unseen. The rule floor can only go up and is
    labelled as a minimum; `decide` and `critic` settle the level. The Reasoner's own level is NOT announced: the Critic
    may still raise it, and a parent who reads "self care" first could leave before the correction arrives."""
    if node == "triage_rules":
        return _floor(update)
    if node in ("decide", "critic"):
        return (update.get("final") or {}).get("urgency")
    if node == "safety_gate" and (update.get("safety") or {}).get("triggered"):
        return "emergency"
    return None


# ---- keep-alive ------------------------------------------------------------------------------------------

async def with_heartbeat(source: AsyncIterator[T], seconds: float = HEARTBEAT_SECONDS) -> AsyncIterator[Any]:
    """Yield the items of `source`, and HEARTBEAT whenever it has been silent for `seconds`.

    The source is consumed by one background task (LangGraph keeps context variables, so it must not hop between
    tasks). If the client goes away, that task is cancelled and the graph stops with it."""
    queue: asyncio.Queue = asyncio.Queue()

    async def pump() -> None:
        try:
            async for item in source:
                await queue.put(("item", item))
            await queue.put(("end", None))
        except Exception as exc:  # noqa: BLE001 - re-raised in the consumer below
            await queue.put(("error", exc))

    task = asyncio.create_task(pump())
    try:
        while True:
            try:
                kind, payload = await asyncio.wait_for(queue.get(), timeout=seconds)
            except asyncio.TimeoutError:
                yield HEARTBEAT
                continue
            if kind == "end":
                return
            if kind == "error":
                raise payload
            yield payload
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
