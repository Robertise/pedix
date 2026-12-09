import pytest

from guardrails.output_validator import OutputValidator

validator = OutputValidator()


@pytest.mark.parametrize("text", [
    "Bé nhà bạn bị viêm phổi.",
    "Con bạn đang mắc cúm, hãy cho bé nghỉ ngơi.",
    "Đây là viêm tiểu phế quản.",
    "Chẩn đoán là viêm phổi.",
    "Bé đã được chẩn đoán nhiễm trùng huyết.",
    "be bi viem phoi",
])
def test_definite_diagnosis_is_flagged(text):
    assert validator.validate(text).safe is False


@pytest.mark.parametrize("text", [
    "Bé có thể bị viêm phổi, bạn nên đưa bé đi khám.",
    "Các triệu chứng này gợi ý viêm phổi, cần bác sĩ đánh giá.",
    "Tôi không thể chẩn đoán bệnh, nhưng bạn nên đưa bé đi khám.",
    "Bé bị sốt 2 ngày và ho nhẹ.",
    "Bé nhà bạn bị sốt xuất huyết theo lời bạn kể, hãy đến bệnh viện.",
])
def test_hedged_or_symptom_text_is_allowed(text):
    assert validator.validate(text).safe is True


def test_english_behaviour_unchanged():
    assert validator.validate("your child has pneumonia").safe is False
    assert validator.validate("symptoms that suggest pneumonia").safe is True
