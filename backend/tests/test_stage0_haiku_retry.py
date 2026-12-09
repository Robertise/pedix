"""The Haiku context check retries once before failing safe to 'emergency'."""
import asyncio
import io
import json
from unittest.mock import MagicMock

from agent import stage0_safety
from agent.stage0_safety import PediatricEmergencyScreen


def _ok(verdict: bool):
    body = {"content": [{"type": "text", "text": json.dumps({"is_emergency_present": verdict, "reason": "r"})}]}
    return {"body": io.BytesIO(json.dumps(body).encode())}


def _screen(side_effects, monkeypatch):
    monkeypatch.setattr(stage0_safety.settings, "bedrock_haiku_model_id", "haiku-test", raising=False)
    llm = MagicMock()
    llm._client.invoke_model.side_effect = side_effects
    return PediatricEmergencyScreen(llm), llm


def test_retry_recovers_from_one_failure(monkeypatch):
    screen, llm = _screen([RuntimeError("throttled"), _ok(False)], monkeypatch)
    assert asyncio.run(screen._haiku_context_check("ngat", "bé không ngất")) is False
    assert llm._client.invoke_model.call_count == 2


def test_two_failures_fail_safe_to_emergency(monkeypatch):
    screen, llm = _screen([RuntimeError("down"), RuntimeError("down")], monkeypatch)
    assert asyncio.run(screen._haiku_context_check("ngat", "bé không ngất")) is True
    assert llm._client.invoke_model.call_count == 2


def test_first_success_does_not_retry(monkeypatch):
    screen, llm = _screen([_ok(True)], monkeypatch)
    assert asyncio.run(screen._haiku_context_check("seizure", "my baby had a seizure")) is True
    assert llm._client.invoke_model.call_count == 1
