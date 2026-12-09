import pytest

from agent.stage_content_check import ContentCheck


def check(message, history=None):
    return ContentCheck.check(message, history or [])


@pytest.mark.parametrize("message,passed,reason", [
    ("hello", False, "greeting"),
    ("Good morning", False, "greeting"),
    ("chào bạn", False, "greeting"),
    ("chào buổi sáng", False, "greeting"),
    ("hi, my baby has a fever", True, "medical_keyword_detected"),
    ("hello doctor my 3 year old has a rash", True, "medical_keyword_detected"),
    ("who are you", False, "vague"),
    ("what can you do", False, "vague"),
    ("please help", False, "vague"),
    ("giúp tôi", False, "vague"),
    ("bạn là ai", False, "vague"),
    ("bé nhà tôi bị sốt", True, "medical_keyword_detected"),
    ("be nha toi bi sot", True, "medical_keyword_detected"),
    ("con toi bi ho", True, "medical_keyword_detected"),
    ("my baby is sick", True, "medical_keyword_detected"),
    ("tôi bé", False, "insufficient_content"),
])
def test_first_message_rules(message, passed, reason):
    result = check(message)
    assert (result.should_pass, result.reason) == (passed, reason)


def test_multi_turn_bypass():
    assert check("hello", [{"role": "user", "content": "x"}]).reason == "multi_turn_bypass"


def test_substring_false_positives_fixed():
    # Old code matched "who" inside "whole" and "nice" inside "nicely" as medical keywords.
    assert check("the whole thing nicely").reason == "sufficient_content"
    # ...and "who are you" was never treated as vague because "who" was a passlist word.
    assert check("who are you").reason == "vague"
