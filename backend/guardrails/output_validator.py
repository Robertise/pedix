import re
from pydantic import BaseModel
from typing import Optional

from common.text_normalize import fold

class ValidationResult(BaseModel):
    safe: bool
    flagged_pattern: Optional[str] = None

# Precision-high patterns to prevent false positives like "your child has good color"
DIAGNOSIS_ASSERTION_PATTERNS = [
    r"your child (has|is suffering from|is diagnosed with)\s+(a |an )?"
    r"(infection|pneumonia|bronchiolitis|otitis|gastroenteritis|"
    r"meningitis|sepsis|dehydration|RSV|strep|flu|influenza|"
    r"[a-z]+itis|[a-z]+osis|[a-z]+emia)",

    r"(this is|that is)\s+(a |an )?(case of |)?"
    r"(infection|pneumonia|bronchiolitis|[a-z]+itis|[a-z]+osis|[a-z]+emia)",

    r"(diagnosed with|diagnosis (is|of))\s+[a-z]+"
]

# Vietnamese equivalents. Written with accents for readability and folded
# (accent-stripped) at import time so they also catch unaccented output.
# Same philosophy as English: flag only DEFINITE statements ("bé bị viêm phổi",
# "đây là viêm phổi"); hedged wording ("bé có thể bị ...", "triệu chứng gợi ý ...")
# is allowed. Both language sets are applied to every output, whatever its language.
_VI_DISEASE = (
    r"(?:viêm [a-zà-ỹ]+(?: [a-zà-ỹ]+)?|nhiễm trùng(?: huyết)?|nhiễm khuẩn|cúm|"
    r"tay chân miệng|thủy đậu|thuỷ đậu|sởi|lao|ho gà|mất nước|suy hô hấp)"
)
VIETNAMESE_DIAGNOSIS_ASSERTION_PATTERNS = [
    # "bé bị viêm phổi", "con bạn đang mắc cúm", "trẻ nhà bạn bị nhiễm trùng"
    r"\b(?:bé|con|trẻ|cháu)(?: nhà)?(?: bạn| của bạn)?(?: đang)? (?:bị|mắc) (?:bệnh )?" + _VI_DISEASE,
    # "đây là viêm tiểu phế quản", "đó là một trường hợp viêm phổi"
    r"\b(?:đây|đó|này) là (?:một )?(?:trường hợp (?:của )?)?" + _VI_DISEASE,
    # "chẩn đoán là ...", "được chẩn đoán ..." (but not "không thể chẩn đoán bệnh")
    r"\bchẩn đoán (?:của bé )?(?:là|bị|mắc)\b",
    r"\b(?:bé|con|trẻ|cháu) (?:đã |sẽ )?được chẩn đoán\b",
]
_VI_COMPILED = [(p, re.compile(fold(p))) for p in VIETNAMESE_DIAGNOSIS_ASSERTION_PATTERNS]

class OutputValidator:
    def validate(self, text: str) -> ValidationResult:
        text_lower = text.lower()
        for pattern in DIAGNOSIS_ASSERTION_PATTERNS:
            if re.search(pattern, text_lower, re.IGNORECASE):
                return ValidationResult(safe=False, flagged_pattern=pattern)
        folded = fold(text)
        for pattern, compiled in _VI_COMPILED:
            if compiled.search(folded):
                return ValidationResult(safe=False, flagged_pattern=pattern)
        return ValidationResult(safe=True)
