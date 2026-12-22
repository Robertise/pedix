"""Usage guard: sign-in, usage limits, and the rule that an emergency is always answered.

No Bedrock, no DynamoDB: the counters run on a fake with the same conditional-increment contract, and the
HTTP tests put a fake agent behind the real routes. The emergency screen is the real ontology screen."""

import asyncio
import types
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest
from botocore.exceptions import ClientError
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from agent.models import AgentResponse, Session, SessionMessage, SSEEventType, SSEStageEvent
from agent.orchestrator import PedixAgent
from agent.stage0_ontology import OntologyScreen
from api.middleware import usage_guard as ug
from api.middleware.usage_guard import UsageGuard

MILD = "My 4-year-old has a runny nose"
EMERGENCIES = ["My 2-year-old is having convulsions", "Con tôi 2 tuổi đang bị co giật"]


class FakeDB:
    def __init__(self, down=False):
        self.used, self.down = {}, down

    async def increment_below(self, table, key, limit, ttl):
        if self.down:
            raise RuntimeError("DynamoDB down")
        await asyncio.sleep(0)
        k = key["usage_key"]
        if self.used.get(k, 0) >= limit:
            return None
        self.used[k] = self.used.get(k, 0) + 1
        return self.used[k]


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture(scope="module")
def screen():
    return OntologyScreen()


def make_guard(screen, db=None, clock=None, now=None, whole=True, **limits):
    values = {"chat_limit_per_minute": 6, "chat_limit_user_day": 40, "chat_limit_session": 30,
              "chat_limit_global_day": 200, **limits}
    return UsageGuard(db or FakeDB(), screen, whole_conversation=whole, limits=types.SimpleNamespace(**values),
                      clock=clock or Clock(), now=now or (lambda: datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc)))


def history(n, text=MILD):
    out = []
    for _ in range(n):
        out += [SessionMessage(role="user", content=text), SessionMessage(role="assistant", content="ok")]
    return out


async def ask(guard, user="u1", message=MILD, hist=(), finish=True, dob=None):
    slot = await guard.admit(user_id=user, message=message, history=list(hist), profile_dob=dob)
    if finish:
        guard.release(user, slot)
    return slot


async def refused(guard, **kw):
    with pytest.raises(HTTPException) as exc:
        await ask(guard, **kw)
    return exc.value


# ---- limits ----------------------------------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_a_caller_who_is_not_signed_in_is_refused_and_not_counted(screen):
    db = FakeDB()
    assert (await refused(make_guard(screen, db), user=None)).status_code == 401
    assert db.used == {}


@pytest.mark.asyncio
async def test_the_seventh_message_in_a_minute_is_refused_until_the_window_moves(screen):
    clock = Clock()
    guard = make_guard(screen, clock=clock)
    for _ in range(6):
        await ask(guard)
        clock.t += 1
    err = await refused(guard)
    assert err.status_code == 429 and err.detail["scope"] == "minute"
    assert err.headers["Retry-After"] == str(err.detail["retry_after"])
    await ask(guard, user="u2")                                  # another user is not affected
    clock.t += err.detail["retry_after"]
    await ask(guard)


@pytest.mark.asyncio
async def test_the_daily_limit_is_per_user_and_says_when_it_resets(screen):
    clock = Clock()
    guard = make_guard(screen, clock=clock)
    for _ in range(40):
        await ask(guard)
        clock.t += 61
    err = await refused(guard)
    assert err.detail["scope"] == "user_day"
    assert err.detail["resets_at"] == "2026-12-23T00:00:01+00:00"
    await ask(guard, user="u2")


@pytest.mark.asyncio
async def test_the_global_limit_stops_many_accounts_and_reopens_the_next_day(screen):
    day = [datetime(2026, 12, 22, 23, 0, tzinfo=timezone.utc)]
    guard = make_guard(screen, now=lambda: day[0])
    for i in range(200):
        await ask(guard, user=f"u{i}")
    assert (await refused(guard, user="new")).detail["scope"] == "global_day"
    day[0] = datetime(2026, 12, 23, 0, 0, 1, tzinfo=timezone.utc)
    await ask(guard, user="new")


@pytest.mark.asyncio
async def test_a_long_session_is_refused_and_a_new_session_works(screen):
    guard = make_guard(screen)
    await ask(guard, hist=history(29))
    err = await refused(guard, hist=history(30))
    assert err.detail["scope"] == "session" and err.detail["resets_at"] is None and err.headers is None
    await ask(guard)


@pytest.mark.asyncio
async def test_parallel_requests_cannot_pass_together(screen):
    db = FakeDB()
    guard = make_guard(screen, db)
    same_user = await asyncio.gather(*(ask(guard, finish=False) for _ in range(5)), return_exceptions=True)
    assert sum(isinstance(r, str) for r in same_user) == 1
    assert all(r.detail["scope"] == "busy" for r in same_user if not isinstance(r, str))

    tight = make_guard(screen, chat_limit_global_day=3)
    many = await asyncio.gather(*(ask(tight, user=f"x{i}") for i in range(10)), return_exceptions=True)
    assert sum(isinstance(r, str) for r in many) == 3


@pytest.mark.asyncio
async def test_a_slot_frees_itself_and_an_old_release_does_not_free_a_newer_slot(screen):
    clock = Clock()
    guard = make_guard(screen, clock=clock)
    first = await ask(guard, finish=False)                       # the stream is never opened
    clock.t += ug.REGISTER_SLOT_SECONDS + 1
    second = await ask(guard, finish=False)
    guard.release("u1", first)
    assert (await refused(guard)).detail["scope"] == "busy"
    guard.extend("u1", second)
    clock.t += ug.REGISTER_SLOT_SECONDS + 1                      # still answering
    assert (await refused(guard)).detail["scope"] == "busy"
    guard.release("u1", second)
    await ask(guard)


@pytest.mark.asyncio
async def test_a_refused_message_leaves_the_user_free_to_send_again(screen):
    guard = make_guard(screen, chat_limit_global_day=0)
    assert (await refused(guard)).detail["scope"] == "global_day"
    assert (await refused(guard)).detail["scope"] == "global_day"  # not "busy"


@pytest.mark.asyncio
async def test_limits_still_hold_when_dynamodb_is_down(screen):
    db = FakeDB()
    guard = make_guard(screen, db, chat_limit_user_day=3)
    await ask(guard)
    db.down = True                                               # the count so far is not forgotten
    await ask(guard)
    await ask(guard)
    assert (await refused(guard)).detail["scope"] == "user_day"


# ---- emergencies -----------------------------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("message", EMERGENCIES)
async def test_an_emergency_is_admitted_when_every_limit_is_used_up(screen, message):
    db = FakeDB()
    guard = make_guard(screen, db, chat_limit_per_minute=0, chat_limit_user_day=0, chat_limit_session=0,
                       chat_limit_global_day=0)
    assert await ask(guard, message=message) is None
    assert await ask(guard, message=PedixAgent.CONFIRM_TRIAGE_PREFIX + message) is None
    assert db.used == {}
    assert (await refused(guard)).status_code == 429


@pytest.mark.asyncio
async def test_an_emergency_is_admitted_while_another_answer_is_running(screen):
    guard = make_guard(screen)
    await ask(guard, finish=False)
    assert await ask(guard, message=EMERGENCIES[0]) is None


@pytest.mark.asyncio
async def test_the_child_profile_age_counts_for_the_emergency_screen(screen):
    from datetime import date, timedelta
    guard = make_guard(screen, chat_limit_global_day=0)
    message = "She has a fever of 38.5 and is feeding poorly"            # an emergency only up to 90 days (D2c)
    assert await ask(guard, message=message, dob=(date.today() - timedelta(days=75)).isoformat()) is None
    assert (await refused(guard, message=message, dob=(date.today() - timedelta(days=900)).isoformat())).status_code == 429


@pytest.mark.asyncio
@pytest.mark.parametrize("prefix", ug.UNSCREENED_PREFIXES)
async def test_an_emergency_word_behind_a_button_token_is_not_a_free_pass(screen, prefix):
    guard = make_guard(screen, chat_limit_global_day=0)
    assert (await refused(guard, message=prefix + EMERGENCIES[0])).status_code == 429


@pytest.mark.asyncio
async def test_an_old_emergency_counts_only_for_pipelines_that_reread_the_conversation(screen):
    past = history(1, EMERGENCIES[0])
    assert await ask(make_guard(screen, chat_limit_global_day=0), hist=past) is None
    legacy = make_guard(screen, chat_limit_global_day=0, whole=False)
    assert (await refused(legacy, hist=past)).status_code == 429


@pytest.mark.asyncio
async def test_a_broken_screen_does_not_open_the_gate():
    broken = types.SimpleNamespace(screen=AsyncMock(side_effect=RuntimeError("boom")))
    guard = make_guard(broken, chat_limit_global_day=0)
    assert (await refused(guard, message=EMERGENCIES[0])).status_code == 429


# ---- DynamoDB --------------------------------------------------------------------------------------------------

def _client_error(code):
    return ClientError({"Error": {"Code": code, "Message": code}}, "op")


@pytest.mark.asyncio
async def test_increment_below_maps_a_failed_condition_to_none_and_raises_the_rest():
    from db.dynamodb_client import DynamoDBClient

    table = types.SimpleNamespace(update_item=lambda **kw: {"Attributes": {"used": 4}})
    db = types.SimpleNamespace(get_table=lambda name: table)
    assert await DynamoDBClient.increment_below(db, "t", {"usage_key": "k"}, 5, 1) == 4

    def fail(code):
        def update_item(**kw):
            raise _client_error(code)
        return update_item
    table.update_item = fail("ConditionalCheckFailedException")
    assert await DynamoDBClient.increment_below(db, "t", {"usage_key": "k"}, 5, 1) is None
    table.update_item = fail("ResourceNotFoundException")
    with pytest.raises(ClientError):
        await DynamoDBClient.increment_below(db, "t", {"usage_key": "k"}, 5, 1)


def test_the_backend_starts_when_it_may_not_create_the_usage_table():
    from db.dynamodb_client import DynamoDBClient
    from db.schemas import TABLE_SCHEMAS

    def run(existing):
        def create_table(**kw):
            assert not any(k.startswith("_") for k in kw)
            raise _client_error("AccessDeniedException")
        resource = types.SimpleNamespace(
            tables=types.SimpleNamespace(all=lambda: [types.SimpleNamespace(name=n) for n in existing]),
            create_table=create_table)
        DynamoDBClient._ensure_tables_sync(types.SimpleNamespace(_resource=resource, _client=None))

    names = [s["TableName"] for s in TABLE_SCHEMAS]
    run([n for n in names if not n.endswith("usage")])
    with pytest.raises(ClientError):                              # the other tables stay mandatory
        run([n for n in names if not n.endswith("sessions")])


# ---- through the real routes -----------------------------------------------------------------------------------

@pytest.fixture
def client(monkeypatch, screen):
    from api.middleware.auth_middleware import get_optional_user
    from api.routes import chat, chat_stream
    from db.session_store import SessionStore

    calls = []

    class FakeAgent:
        async def run(self, message, session_id, **kw):
            calls.append(message)
            return AgentResponse(type="general", parent_message="ok", session_id=session_id, reasoning_trace={})

        async def run_streaming(self, message, session_id, **kw):
            calls.append(message)
            yield SSEStageEvent(event=SSEEventType.DONE)

    agent = FakeAgent()
    guard = make_guard(screen, chat_limit_user_day=2)
    session = Session(session_id="s", user_id="u1", messages=[], created_at="2026-12-22T00:00:00Z", ttl=1)
    monkeypatch.setattr(ug, "_guard", guard)
    monkeypatch.setattr(chat, "agent", agent)
    monkeypatch.setattr(chat_stream, "_agent", agent)
    monkeypatch.setattr(SessionStore, "get_session", AsyncMock(return_value=session))

    app = FastAPI()
    app.include_router(chat.router, prefix="/api/chat")
    app.include_router(chat_stream.router, prefix="/api/chat")
    user = {"value": {"user_id": "u1", "isAdmin": False}}
    app.dependency_overrides[get_optional_user] = lambda: user["value"]
    return types.SimpleNamespace(http=TestClient(app), calls=calls, user=user, guard=guard, session=session)


@pytest.mark.parametrize("path", ["/api/chat/message", "/api/chat/register"])
def test_both_routes_refuse_an_anonymous_caller_before_the_agent_runs(client, path):
    client.user["value"] = None
    client.session.user_id = "anonymous"
    assert client.http.post(path, json={"session_id": "s", "message": MILD}).status_code == 401
    assert client.calls == []


def test_both_routes_share_one_quota_and_an_emergency_still_gets_through(client):
    def register(message):
        return client.http.post("/api/chat/register", json={"session_id": "s", "message": message})

    first = register(MILD)
    assert first.status_code == 200
    busy = client.http.post("/api/chat/message", json={"session_id": "s", "message": MILD})
    assert busy.status_code == 429 and busy.json()["detail"]["scope"] == "busy"
    stream = client.http.get("/api/chat/stream", params={"request_id": first.json()["request_id"]})
    assert '"done"' in stream.text                               # the finished stream released the slot
    assert client.http.post("/api/chat/message", json={"session_id": "s", "message": MILD}).status_code == 200

    over = register(MILD)
    assert over.status_code == 429 and over.json()["detail"]["scope"] == "user_day"
    assert int(over.headers["Retry-After"]) > 0
    emergency = register(EMERGENCIES[1])
    assert emergency.status_code == 200
    client.http.get("/api/chat/stream", params={"request_id": emergency.json()["request_id"]})
    assert client.calls == [MILD, MILD, EMERGENCIES[1]]


def test_a_failing_agent_releases_the_slot(client):
    from api.routes import chat
    chat.agent.run = AsyncMock(side_effect=RuntimeError("bedrock down"))
    for _ in range(2):
        r = client.http.post("/api/chat/message", json={"session_id": "s", "message": MILD})
        assert r.status_code == 200 and r.json()["type"] == "error"
