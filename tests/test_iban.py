from core.iban import (
    check_iban_legitimacy,
    clean_iban_candidate,
    compare_ibans,
    levenshtein_distance,
)


def test_clean_iban_candidate_valid():
    raw = "TR33 0006 1005 1978 6457 8413 26"
    assert clean_iban_candidate(raw) == "TR330006100519786457841326"


def test_clean_iban_candidate_invalid_returns_none():
    assert clean_iban_candidate("not-an-iban") is None
    assert clean_iban_candidate("") is None


def test_check_iban_legitimacy():
    assert check_iban_legitimacy("TR330006100519786457841326") is True
    assert check_iban_legitimacy("TR") is False
    assert check_iban_legitimacy(None) is False


def test_levenshtein_and_match_threshold():
    iban1 = "TR330006100519786457841326"
    iban2 = "TR330006100519786457841327"
    assert levenshtein_distance(iban1[2:], iban2[2:]) == 1
    assert compare_ibans(iban1, iban2, 2) is True
    assert compare_ibans(iban1, iban2, 0) is False


def test_compare_ibans_missing_sides():
    boxed = "TR330006100519786457841326"
    assert compare_ibans(None, boxed, 2) is False
    assert compare_ibans(boxed, None, 2) is None
    assert compare_ibans(None, None, 2) is None
