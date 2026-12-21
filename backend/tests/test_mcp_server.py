"""The MCP server exposes read-only, deterministic PedOnto tools. These tests call the tools directly and through the server."""

import asyncio
import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from mcp_server.server import build_server
from mcp_server.tools import DISCLAIMER, PedOntoTools


@pytest.fixture(scope="module")
def tools():
    return PedOntoTools()


@pytest.fixture(scope="module")
def server(tools):
    return build_server(tools)


def call(server, name, args):
    result = asyncio.run(server.call_tool(name, args))
    return json.loads(result.content[0].text)


# ---- triage_assess ---------------------------------------------------------------------------------------

def test_a_young_infant_with_fever_and_poor_feeding_is_an_emergency_with_sources(tools):
    r = tools.triage_assess("My 2-month-old has a fever of 38.5 and is feeding poorly")
    assert r["status"] == "ok" and r["urgency"] == "emergency"
    assert r["age_days"] == 60
    assert r["rules"] and all(rule["sources"] for rule in r["rules"])
    assert all(rule["label"] != rule["id"] for rule in r["rules"]), "rules must have a readable label"
    assert r["disclaimer"] == DISCLAIMER and r["ontology"]["version"]


def test_vietnamese_input_and_output(tools):
    r = tools.triage_assess("Bé 2 tháng tuổi sốt 38.5 bú kém", lang="vi")
    assert r["urgency"] == "emergency"
    assert any(f["label"] == "sốt" for f in r["findings"])


def test_the_age_argument_beats_the_text_and_units_agree(tools):
    by_days = tools.triage_assess("my baby has a fever of 38.5", age_days=60)
    by_months = tools.triage_assess("my baby has a fever of 38.5", age_months=2)
    assert by_days["age_days"] == by_months["age_days"] == 60
    assert by_days["urgency"] == by_months["urgency"]


def test_an_explicit_age_beats_the_age_written_in_the_message(tools):
    r = tools.triage_assess("my 2-month-old has a fever of 38.5", age_days=400)
    assert r["age_days"] == 400


def test_a_missing_age_asks_for_the_age_instead_of_guessing(tools):
    r = tools.triage_assess("my baby has a fever")
    assert r["status"] == "needs_age" and "urgency" not in r


def test_not_enough_information_is_not_reported_as_safe(tools):
    r = tools.triage_assess("my child is 4 years old and just seems a bit off")
    assert r["status"] == "needs_more_information" and r["urgency"] is None


def test_input_limits(tools):
    assert tools.triage_assess("   ")["status"] == "needs_message"
    with pytest.raises(ValueError):
        tools.triage_assess("x" * 5000, age_days=10)
    with pytest.raises(ValueError):
        tools.triage_assess("fever", age_days=-1)
    with pytest.raises(ValueError):
        tools.triage_assess("fever", age_years=40)


def test_same_input_same_output(tools):
    msg = "3 year old with cough and fast breathing for 2 days"
    assert tools.triage_assess(msg) == tools.triage_assess(msg)


def test_next_questions_can_only_raise(tools):
    r = tools.triage_assess("my 8-month-old has a fever")
    order = ["self_care", "routine", "soon", "urgent", "emergency"]
    base = order.index(r["urgency"]) if r["urgency"] else -1
    assert all(order.index(q["could_raise_to"]) > base for q in r["next_questions"])


# ---- concepts and medicines ------------------------------------------------------------------------------

def test_search_finds_concepts_in_both_languages_with_or_without_tone_marks(tools):
    en = tools.search_concepts("fever", kind="Finding")
    assert any(x["id"] == "PO:fd_fever" for x in en["results"])
    vi = tools.search_concepts("sot", lang="vi")
    assert any(x["id"] == "PO:fd_fever" for x in vi["results"])
    assert tools.search_concepts("zzzzqq")["results"] == []
    with pytest.raises(ValueError):
        tools.search_concepts("fever", kind="Planet")


def test_explain_a_finding_a_rule_and_a_bad_id(tools):
    f = tools.explain_concept("PO:fd_fever")
    assert f["type"] == "Finding" and f["used_by_rules"]
    rule_id = f["used_by_rules"][0]["id"]
    r = tools.explain_concept(rule_id)
    assert r["type"] == "TriageRule" and r["concludes"]["id"].startswith("PO:") and r["sources"]
    assert tools.explain_concept("fd_fever")["id"] == "PO:fd_fever"
    with pytest.raises(ValueError):
        tools.explain_concept("PO:does_not_exist")


def test_medicine_cautions_follow_the_ontology(tools):
    r = tools.medicine_cautions("aspirin", age_years=5)
    assert r["status"] == "ok" and r["results"][0]["do_not_give_at_home"] is True and r["results"][0]["reasons"]
    ok = tools.medicine_cautions("ORS", age_years=5)
    assert ok["results"][0]["do_not_give_at_home"] is False
    assert tools.medicine_cautions("unobtainium", age_years=5)["status"] == "unknown_medication"
    assert tools.medicine_cautions("aspirin")["status"] == "needs_age"


def test_ontology_info(tools):
    info = tools.ontology_info()
    assert info["name"] == "PedOnto" and info["counts"]["Finding"] > 50 and "CC BY-NC-SA" in info["data_licence"]


# ---- the server ------------------------------------------------------------------------------------------

def test_the_server_lists_exactly_the_five_read_only_tools(server):
    listed = asyncio.run(server.list_tools())
    assert sorted(t.name for t in listed) == ["explain_concept", "medicine_cautions", "ontology_info", "search_concepts", "triage_assess"]
    for t in listed:
        assert t.annotations.read_only_hint is True and t.annotations.destructive_hint is False
        assert t.description


def test_tool_calls_work_through_the_server_and_validate_input(server):
    r = call(server, "triage_assess", {"message": "baby 3 weeks old, fever 38.2", "lang": "en"})
    assert r["urgency"] in {"urgent", "emergency"}
    with pytest.raises(ToolError):
        asyncio.run(server.call_tool("triage_assess", {"message": "fever", "age_days": -5}))
    with pytest.raises(ToolError):
        asyncio.run(server.call_tool("triage_assess", {"message": ""}))


def test_the_server_has_no_write_or_network_tools(server):
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert not {n for n in names if any(w in n for w in ("write", "delete", "save", "send", "fetch", "update"))}


def test_the_server_starts_over_stdio_and_answers(tmp_path):
    """The real entry point, as Claude Desktop starts it: `python -m mcp_server`."""
    import os
    import sys
    from pathlib import Path

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    root = Path(__file__).resolve().parents[2]
    params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_server"], cwd=str(root),
                                   env={**os.environ, "PYTHONPATH": os.pathsep.join([str(root), str(root / "backend")])})

    async def go():
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            result = await session.call_tool("triage_assess", {"message": "baby 10 days old with fever"})
            return [t.name for t in tools.tools], json.loads(result.content[0].text)

    names, answer = asyncio.run(asyncio.wait_for(go(), timeout=60))
    assert "triage_assess" in names and answer["urgency"] in {"urgent", "emergency"}
