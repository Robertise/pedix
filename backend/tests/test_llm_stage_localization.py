"""
Phase 3: every LLM stage receives the language directive and a scaled token budget,
and parent-facing canned text (checklist, warnings, out-of-scope) is localized.
The Bedrock client is replaced by stubs that record what they were called with.
"""
import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from agent.models import CarePathway, ChildProfile, ReasoningTrace, UrgencyLevel
from agent.stage1_analysis import IntentDetector, Stage1Analyzer
from agent.stage3_reasoning import Stage3Reasoner
from agent.stage4_reflection import Stage4Reflector
from agent.stage5_output import Stage5OutputGenerator
from agent import stage_general_rag
from agent.stage_general_rag import GeneralRAGHandler
from common.age_utils import AgeGroup
from localization import get_locale

EN, VI = get_locale("en"), get_locale("vi")

PATHWAY = CarePathway(
    urgency_level=UrgencyLevel.SOON,
    care_setting="Pediatrician",
    immediate_actions=["Keep child hydrated"],
    clinical_reasoning="Fever without red flags.",
    supporting_guidelines=["NICE_chunk1"],
)
CHUNKS = [{"chunk_id": "c1", "text": "Fever management", "source_authority": "NICE"}]


def run(coro):
    return asyncio.run(coro)


def check_call(kwargs, locale, base_tokens):
    assert kwargs["max_tokens"] == locale.scale_tokens(base_tokens)
    if locale.lang == "vi":
        assert "Vietnamese" in kwargs["system"] and "bạn" in kwargs["system"]
    else:
        assert "in English" in kwargs["system"] and "Write every free-text field in English" in kwargs["system"].split("LANGUAGE:")[-1]


@pytest.mark.parametrize("locale", [EN, VI])
def test_stage1_analyze(locale):
    llm = MagicMock()
    llm.ainvoke_with_tools = AsyncMock(return_value={
        "child_age_resolved": True, "child_age_days": 60,
        "symptom_summary": "Bé sốt 38,5°C", "symptom_summary_en": "Baby has a fever of 38.5C",
        "needs_clarification": False, "clarification_questions": [], "clarification_options": [],
    })
    analysis = run(Stage1Analyzer(llm).analyze([{"role": "user", "content": "x"}], None, locale))
    check_call(llm.ainvoke_with_tools.call_args.kwargs, locale, Stage1Analyzer.MAX_TOKENS)
    assert analysis.symptom_summary_en == "Baby has a fever of 38.5C"


def test_stage1_tool_schema_requires_english_summary():
    from agent.stage1_analysis import INTENT_CLASSIFICATION_TOOL, QUERY_ANALYSIS_TOOL
    assert "symptom_summary_en" in QUERY_ANALYSIS_TOOL["input_schema"]["required"]
    assert "topic_summary_en" in INTENT_CLASSIFICATION_TOOL["input_schema"]["required"]


def test_stage1_missing_english_summary_falls_back_to_none():
    analyzer = Stage1Analyzer(MagicMock())
    parsed = analyzer._parse_tool_input({
        "child_age_resolved": True, "child_age_days": 30, "symptom_summary": "fever",
        "needs_clarification": False, "clarification_questions": [], "clarification_options": [],
    }, None)
    assert parsed.symptom_summary_en is None   # orchestrator then uses symptom_summary


def test_stage1_drops_vietnamese_age_questions_once_age_is_known():
    analyzer = Stage1Analyzer(MagicMock())
    parsed = analyzer._parse_tool_input({
        "child_age_resolved": True, "child_age_days": 30, "symptom_summary": "s",
        "needs_clarification": True,
        "clarification_questions": ["Bé nhà bạn bao nhiêu tuổi?", "Bé sốt bao lâu rồi?", "How old is your child?"],
        "clarification_options": [],
    }, None)
    assert parsed.clarification_questions == ["Bé sốt bao lâu rồi?"]


@pytest.mark.parametrize("locale", [EN, VI])
def test_intent_detector(locale):
    llm = MagicMock()
    llm.ainvoke_with_tools = AsyncMock(return_value={
        "intent": "general", "topic_summary": "RSV là gì", "topic_summary_en": "What is RSV",
    })
    result = run(IntentDetector(llm).classify([{"role": "user", "content": "RSV là gì?"}], locale))
    check_call(llm.ainvoke_with_tools.call_args.kwargs, locale, IntentDetector.MAX_TOKENS)
    assert result.topic_summary_en == "What is RSV"


@pytest.mark.parametrize("locale", [EN, VI])
def test_stage3_reason(locale):
    llm = MagicMock()
    llm.ainvoke_with_tools_loop = AsyncMock(return_value=({
        "urgency_level": "soon", "care_setting": "Pediatrician", "immediate_actions": ["a"],
        "clinical_reasoning": "r", "supporting_guidelines": [],
    }, {}))
    reasoner = Stage3Reasoner(llm, openfda_client=MagicMock())
    pathway = run(reasoner.reason([{"role": "user", "content": "x"}], CHUNKS, AgeGroup.INFANT, locale))
    check_call(llm.ainvoke_with_tools_loop.call_args.kwargs, locale, Stage3Reasoner.MAX_TOKENS)
    assert pathway.urgency_level == UrgencyLevel.SOON   # enums stay English


@pytest.mark.parametrize("locale", [EN, VI])
def test_stage4_reflect(locale):
    llm = MagicMock()
    llm.ainvoke_with_tools = AsyncMock(return_value={"is_complete": True, "missing_info": "", "reason": "ok"})
    run(Stage4Reflector(llm).reflect(PATHWAY, CHUNKS, AgeGroup.INFANT, locale))
    check_call(llm.ainvoke_with_tools.call_args.kwargs, locale, Stage4Reflector.MAX_TOKENS)


@pytest.mark.parametrize("locale", [EN, VI])
def test_stage5_generate(locale):
    llm = MagicMock()
    llm.ainvoke_text = AsyncMock(return_value="reply")
    out = run(Stage5OutputGenerator(llm).generate(PATHWAY, CHUNKS, ReasoningTrace(), locale))
    kwargs = llm.ainvoke_text.call_args.kwargs
    assert kwargs["max_tokens"] == locale.scale_tokens(Stage5OutputGenerator.MAX_TOKENS)
    assert ("Vietnamese" in kwargs["system"]) == (locale.lang == "vi")
    if locale.lang == "vi":
        assert any("sổ tiêm chủng" in item for item in out.pre_visit_checklist)
        assert any("tím tái" in w for w in out.warning_signs)
    else:
        assert any("vaccination record" in item for item in out.pre_visit_checklist)
        assert any("breathing" in w for w in out.warning_signs)
    # source citations keep their English authority labels
    assert out.cited_sources[0]["source_authority"] == "NICE"


def test_stage5_default_locale_is_english():
    llm = MagicMock()
    llm.ainvoke_text = AsyncMock(return_value="reply")
    run(Stage5OutputGenerator(llm).generate(PATHWAY, CHUNKS, ReasoningTrace()))
    assert "Vietnamese" not in llm.ainvoke_text.call_args.kwargs["system"]


# ── General RAG ───────────────────────────────────────────────────────────────
@pytest.fixture
def embed_spy(monkeypatch):
    seen = []
    monkeypatch.setattr(stage_general_rag, "embed", lambda text: seen.append(text) or [0.0] * 384)
    return seen


def make_handler(chunks):
    retriever = MagicMock()
    retriever.retrieve_general = AsyncMock(return_value=chunks)
    llm = MagicMock()
    llm.ainvoke_text = AsyncMock(return_value="That topic isn't covered in my pediatric knowledge base.")
    return GeneralRAGHandler(retriever, llm), retriever, llm


def test_general_rag_out_of_scope_is_localized(embed_spy):
    handler, _, _ = make_handler([])
    vi = run(handler.handle("RSV là gì", [], VI, retrieval_query="What is RSV"))
    en = run(handler.handle("What is RSV", [], EN))
    assert "cơ sở kiến thức nhi khoa" in vi.text
    assert "knowledge base" in en.text


def test_general_rag_uses_english_query_for_search(embed_spy):
    handler, retriever, llm = make_handler([])
    run(handler.handle("RSV là gì", [], VI, retrieval_query="What is RSV"))
    assert embed_spy == ["What is RSV"]
    assert retriever.retrieve_general.call_args.kwargs["query_text"] == "What is RSV"
    llm.ainvoke_text.assert_not_called()          # no translation call needed


def test_general_rag_translates_vietnamese_topic_when_no_english_given(embed_spy):
    handler, _, llm = make_handler([])
    llm.ainvoke_text = AsyncMock(return_value="What is RSV")
    run(handler.handle("RSV là gì", [], VI))
    assert embed_spy == ["What is RSV"]


def test_general_rag_translation_failure_falls_back(embed_spy):
    handler, _, llm = make_handler([])
    llm.ainvoke_text = AsyncMock(side_effect=RuntimeError("bedrock down"))
    run(handler.handle("RSV là gì", [], VI))
    assert embed_spy == ["RSV là gì"]


def test_general_rag_vietnamese_answer_gets_localized_nudge_and_directive(embed_spy):
    chunk = {"text": "RSV is a virus", "source_authority": "CDC", "doc_id": "d1", "rerank_score": 0.9}
    handler, _, llm = make_handler([chunk])
    llm.ainvoke_text = AsyncMock(return_value="RSV là một loại virus.")
    result = run(handler.handle("RSV là gì", [], VI, retrieval_query="What is RSV"))
    kwargs = llm.ainvoke_text.call_args.kwargs
    assert "Vietnamese" in kwargs["system"] and kwargs["max_tokens"] == VI.scale_tokens(400)
    assert result.text.endswith(VI.t("soft_nudge"))
    assert result.cited_sources == [{"source_authority": "CDC", "doc_id": "d1"}]
