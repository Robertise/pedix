"""Static check: every stage call in the orchestrator is given the locale."""
import re
from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "agent" / "orchestrator.py").read_text(encoding="utf-8")

CALLS = {
    "intent_detector.classify": 2,
    "stage1.analyze": 2,
    "stage3.reason": 2,
    "stage4.reflect": 2,
    "stage5.generate": 2,
    "general_rag_handler.handle": 3,
    "safety_screen.screen": 2,
}


def _call_texts(name):
    texts = []
    for m in re.finditer(re.escape(name) + r"\(", SRC):
        depth, i = 1, m.end()
        while depth:
            depth += {"(": 1, ")": -1}.get(SRC[i], 0)
            i += 1
        texts.append(SRC[m.start():i])
    return texts


def test_every_call_site_passes_locale():
    for name, expected in CALLS.items():
        calls = _call_texts(name)
        assert len(calls) == expected, (name, len(calls))
        for call in calls:
            assert "locale" in call, f"{name} call does not pass locale: {call[:80]}"


def test_retrieval_uses_english_summary():
    assert SRC.count("analysis.symptom_summary_en or analysis.symptom_summary") == 2
