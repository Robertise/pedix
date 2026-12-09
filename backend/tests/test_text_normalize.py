from common.text_normalize import fold, contains_keyword, has_vietnamese_diacritics


def test_fold_removes_diacritics_and_d_stroke():
    assert fold("Co Giật") == "co giat"
    assert fold("đau bụng") == "dau bung"
    assert fold("  thóp   phồng ") == "thop phong"


def test_fold_straightens_apostrophes():
    assert fold("won’t wake") == "won't wake"


def test_keyword_matches_accented_and_unaccented_input():
    for text in ("bé bị co giật", "be bi co giat", "BÉ BỊ CO GIẬT"):
        assert contains_keyword(fold(text), "co giật")


def test_whole_word_matching():
    assert not contains_keyword(fold("they are benefitting from rest"), "fitting")
    assert contains_keyword(fold("she was fitting on the floor"), "fitting")
    assert not contains_keyword(fold("the whole family"), "who")


def test_english_inflections_allowed():
    assert contains_keyword(fold("he had two seizures today"), "seizure")
    assert contains_keyword(fold("she is convulsing"), "convulsing")


def test_phrase_spans_whitespace():
    assert contains_keyword(fold("lips look   blue"), "lips look blue")
    assert contains_keyword(fold("bulging   fontanelle"), "bulging fontanelle")


def test_has_vietnamese_diacritics():
    assert has_vietnamese_diacritics("con tôi bị sốt")
    assert not has_vietnamese_diacritics("my baby has a fever")
    assert not has_vietnamese_diacritics("café")  # shared with other languages
