"""
Usage guard: decides, before any model call, whether a chat message may run.

Order of checks (the first that fails answers the request):
  1. Signed in?            no  -> 401. The web UI already asks for sign-in; this closes the direct API route.
  2. Emergency message?    yes -> admitted, never refused and never counted.
  3. Session length, one answer at a time, per-minute, per-day and global daily limits -> 429.

Why emergencies come before the limits: a parent who reports a convulsion must get the emergency card
even when their quota is used up. It is also cheap: the ontology screen makes no model call, and the
pipeline answers a triggered screen from a fixed text. (An emergency sign given as the reply to a
clarification card resumes a paused run and can still use the model, but that run was counted when it
started, so the extra cost is bounded by the global limit.)

Where the counters live:
  * per-minute window and "one answer at a time": in memory. The backend runs a single worker.
  * daily counters: DynamoDB (`pedix_usage`), so a restart does not reset the spending ceiling. If
    DynamoDB fails, an in-memory copy keeps enforcing the limits; the guard never fails open.

A refusal has the body {"detail": {"code", "scope", "retry_after", "resets_at", "message"}}, so the UI
can show its own localized text. `resets_at` is null when waiting does not help (session limit).
"""

from __future__ import annotations

import logging
import time
import uuid
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

from fastapi import HTTPException

from agent.orchestrator import PedixAgent
from agent.stage0_ontology import OntologyScreen
from config import settings
from db.dynamodb_client import get_dynamodb_client
from db.schemas import get_table_name
from pipeline_config import selected_pipeline

logger = logging.getLogger(__name__)

WINDOW_SECONDS = 60
REGISTER_SLOT_SECONDS = 60       # same as PendingRequestStore.TTL_SECONDS: a never-opened stream frees the slot
ANSWER_SLOT_SECONDS = 180        # upper bound for one answer, in case the release is missed
USAGE_TTL_SECONDS = 2 * 86_400
GLOBAL_KEY = "global"

# These tokens go straight to the legacy handlers without passing the emergency screen,
# so an emergency word behind them must not buy a free model call.
UNSCREENED_PREFIXES = (PedixAgent.CONFIRM_GENERAL_PREFIX, PedixAgent.GENERAL_INTRO_PREFIX)

# Pipelines whose safety gate reads every user message of the session; the others read the newest one only.
WHOLE_CONVERSATION_PIPELINES = ("graph", "single_onto")

_MESSAGES = {
    "session": "This chat has reached its message limit. Please start a new chat.",
    "busy": "Please wait for the current answer to finish.",
    "minute": "Too many messages in a short time. Please wait a moment.",
    "user_day": "You have reached today's message limit.",
    "global_day": "The demo has reached today's message limit.",
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class UsageGuard:
    def __init__(self, db: Any, screen: Any, *, whole_conversation: bool = True, limits: Any = settings,
                 clock: Callable[[], float] = time.monotonic, now: Callable[[], datetime] = _utc_now) -> None:
        self._db = db
        self._screen = screen
        self._whole_conversation = whole_conversation
        self._limits = limits
        self._clock = clock
        self._now = now
        self._recent: dict[str, deque[float]] = {}              # user -> times of admitted messages
        self._slots: dict[str, tuple[str, float]] = {}          # user -> (slot id, expiry)
        self._daily: dict[str, int] = {}                        # in-memory copy of today's DynamoDB counters
        self._daily_date = ""

    # ---- public ----------------------------------------------------------------------------------------

    async def admit(self, *, user_id: Optional[str], message: str, history: list,
                    profile_dob: Optional[str] = None) -> Optional[str]:
        """Admit the message or raise 401 / 429. Returns the slot to release after the answer
        (None for an emergency, which takes no slot)."""
        if not user_id:
            raise HTTPException(status_code=401, detail="Please sign in to use the chat.")

        user_texts = [m.content for m in history if m.role == "user"]
        if await self._is_emergency(message, user_texts, profile_dob):
            return None

        if len(user_texts) >= self._limits.chat_limit_session:
            raise self._refusal("session")

        # No `await` between reading and taking the slot, so two parallel requests cannot both get it.
        now = self._clock()
        held = self._slots.get(user_id)
        if held and held[1] > now:
            raise self._refusal("busy", 5)
        self._forget_old(now)
        recent = self._recent.setdefault(user_id, deque())
        if len(recent) >= self._limits.chat_limit_per_minute:
            oldest = recent[0] if recent else now
            raise self._refusal("minute", int(oldest + WINDOW_SECONDS - now) + 1)
        slot = uuid.uuid4().hex
        self._slots[user_id] = (slot, now + REGISTER_SLOT_SECONDS)
        recent.append(now)

        try:
            await self._count_for_today(user_id)
        except BaseException:
            self.release(user_id, slot)
            raise
        return slot

    def extend(self, user_id: Optional[str], slot: Optional[str]) -> None:
        """The answer has started: keep the slot for as long as an answer may take."""
        if slot and user_id and self._slots.get(user_id, ("", 0))[0] == slot:
            self._slots[user_id] = (slot, self._clock() + ANSWER_SLOT_SECONDS)

    def release(self, user_id: Optional[str], slot: Optional[str]) -> None:
        if slot and user_id and self._slots.get(user_id, ("", 0))[0] == slot:
            del self._slots[user_id]

    # ---- emergency screen ------------------------------------------------------------------------------

    async def _is_emergency(self, message: str, user_texts: list[str], profile_dob: Optional[str]) -> bool:
        if message.startswith(UNSCREENED_PREFIXES):
            return False
        message = message.removeprefix(PedixAgent.CONFIRM_TRIAGE_PREFIX).strip()
        text = "\n".join([*user_texts, message]) if self._whole_conversation else message
        try:
            flag, _ = await self._screen.screen(text, profile_dob)
        except Exception:  # noqa: BLE001 - the limits still apply, and a refusal names the emergency number
            logger.exception("usage guard: emergency screen failed")
            return False
        return bool(flag and flag.detected)

    # ---- counters --------------------------------------------------------------------------------------

    def _forget_old(self, now: float) -> None:
        """Drop everything older than one window, so the dictionaries stay small."""
        for user, times in list(self._recent.items()):
            while times and now - times[0] >= WINDOW_SECONDS:
                times.popleft()
            if not times:
                del self._recent[user]
        for user, (_, expiry) in list(self._slots.items()):
            if expiry <= now:
                del self._slots[user]

    async def _count_for_today(self, user_id: str) -> None:
        today = self._now().strftime("%Y-%m-%d")
        if today != self._daily_date:
            self._daily, self._daily_date = {}, today
        for scope, name, limit in (("user_day", f"user#{user_id}", self._limits.chat_limit_user_day),
                                   ("global_day", GLOBAL_KEY, self._limits.chat_limit_global_day)):
            if not await self._take(f"{today}#{name}", limit):
                logger.warning("usage guard: daily limit reached (%s)", scope)
                raise self._refusal(scope, self._seconds_to_midnight())

    async def _take(self, key: str, limit: int) -> bool:
        if limit <= 0:
            return False
        try:
            used = await self._db.increment_below(get_table_name("usage"), {"usage_key": key}, limit,
                                                  int(time.time()) + USAGE_TTL_SECONDS)
        except Exception as exc:  # noqa: BLE001 - never fail open: count in memory instead
            logger.error("usage guard: DynamoDB unavailable, counting in memory: %s", exc)
            if self._daily.get(key, 0) >= limit:
                return False
            self._daily[key] = self._daily.get(key, 0) + 1
            return True
        self._daily[key] = limit if used is None else max(used, self._daily.get(key, 0))
        return used is not None

    # ---- refusals --------------------------------------------------------------------------------------

    def _seconds_to_midnight(self) -> int:
        now = self._now()
        midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        return int((midnight - now).total_seconds()) + 1

    def _refusal(self, scope: str, retry_after: Optional[int] = None) -> HTTPException:
        resets_at = None
        if retry_after is not None:
            resets_at = (self._now() + timedelta(seconds=retry_after)).isoformat(timespec="seconds")
        return HTTPException(
            status_code=429,
            detail={"code": "usage_limit", "scope": scope, "retry_after": retry_after, "resets_at": resets_at,
                    "message": _MESSAGES[scope]},
            headers={"Retry-After": str(retry_after)} if retry_after is not None else None,
        )


_guard: Optional[UsageGuard] = None


def get_usage_guard(agent: Any) -> UsageGuard:
    """Process-wide guard, shared by /message, /register and /stream. It reuses the agent's ontology
    screen when it has one, so the emergency decision is the one the pipeline itself will make."""
    global _guard
    if _guard is None:
        screen = getattr(agent, "safety_screen", None)
        if not isinstance(screen, OntologyScreen):
            screen = OntologyScreen()
        _guard = UsageGuard(get_dynamodb_client(), screen,
                            whole_conversation=selected_pipeline() in WHOLE_CONVERSATION_PIPELINES)
    return _guard
