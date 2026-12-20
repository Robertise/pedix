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


@pytest.mark.parametrize("message", [
    # v2_036 (eval A0-s0onto): "his" matched the greeting "hi" and the message was answered as a greeting
    "My 33-day-old is lying limp and does not move at all, even when I pick him up or flick the soles of his feet.",
    "He cannot move his arm since he fell off the bed this morning, please help",
    "Bé nhà mình nằm im không cử động, mình gọi mãi bé cũng không phản ứng gì, giúp tôi với",
])
def test_long_description_is_never_a_greeting_or_vague(message):
    result = check(message)
    assert result.should_pass and result.reason == "sufficient_content"


@pytest.mark.parametrize("message,reason", [
    ("hi", "greeting"), ("hello there", "greeting"), ("hey, good morning", "greeting"),
    ("can you help", "vague"), ("please help me", "vague"),
])
def test_short_greetings_and_pleas_still_stop(message, reason):
    assert check(message).reason == reason
