"""Unit tests for Siri Bhoovalaya 1–64 symbol mapping, Kannada Unicode composition, and validation."""

import unicodedata
import pytest

from siri_bhoovalaya.decode.kannada_composer import (
    REFERENCE_1_64_SYMBOL_TABLE,
    REFERENCE_BY_NUMBER,
    compose_kannada_aksharas,
    is_valid_numeric_symbol,
    validate_kannada_unicode,
)


@pytest.mark.unit
def test_all_64_approved_symbol_mappings_complete_and_nfc():
    assert len(REFERENCE_1_64_SYMBOL_TABLE) == 64
    assert set(REFERENCE_BY_NUMBER.keys()) == set(range(1, 65))
    for num in range(1, 65):
        entry = REFERENCE_BY_NUMBER[num]
        assert entry.kannada
        assert entry.transliteration
        assert entry.kannada == unicodedata.normalize("NFC", entry.kannada)
        assert entry.category in {"VOWEL", "CONSONANT", "YOGAVAHA"}


@pytest.mark.unit
def test_numeric_domain_validation_rejects_0_and_280():
    for valid_n in (1, 2, 27, 28, 60, 64):
        assert is_valid_numeric_symbol(valid_n) is True
    for invalid_n in (-5, 0, 65, 82, 83, 123, 280, 537):
        assert is_valid_numeric_symbol(invalid_n) is False


@pytest.mark.unit
def test_kannada_consonants_independent_and_dependent_vowel_signs():
    # Independent vowels (when not preceded by consonant+virama)
    assert compose_kannada_aksharas(["ಅ", "ಆ", "ಇ", "ಈ", "ಉ", "ಊ", "ಎ", "ಏ", "ಐ", "ಒ", "ಓ", "ಔ"]) == "ಅಆಇಈಉಊಎಏಐಒಓಔ"

    # Consonant + inherent vowel 'ಅ' drops virama
    assert compose_kannada_aksharas(["ಕ್", "ಅ"]) == "ಕ"

    # Consonant + dependent vowel signs (matras)
    expected_matras = [
        (["ಕ್", "ಆ"], "ಕಾ"),
        (["ಕ್", "ಇ"], "ಕಿ"),
        (["ಕ್", "ಈ"], "ಕೀ"),
        (["ಕ್", "ಉ"], "ಕು"),
        (["ಕ್", "ಊ"], "ಕೂ"),
        (["ಕ್", "ಋ"], "ಕೃ"),
        (["ಕ್", "ಎ"], "ಕೆ"),
        (["ಕ್", "ಏ"], "ಕೇ"),
        (["ಕ್", "ಐ"], "ಕೈ"),
        (["ಕ್", "ಒ"], "ಕೊ"),
        (["ಕ್", "ಓ"], "ಕೋ"),
        (["ಕ್", "ಔ"], "ಕೌ"),
    ]
    for toks, expected in expected_matras:
        out = compose_kannada_aksharas(toks)
        assert out == expected
        val = validate_kannada_unicode(out)
        assert val["is_valid"] is True
        assert val["nfc_normalized"] is True


@pytest.mark.unit
def test_kannada_virama_conjuncts_and_combining_marks():
    # Consonant clusters / conjuncts
    assert compose_kannada_aksharas(["ಷ್", "ಟ್", "ಅ"]) == "ಷ್ಟ"
    assert compose_kannada_aksharas(["ಪ್", "ರ್", "ಆ"]) == "ಪ್ರಾ"
    assert compose_kannada_aksharas(["ರ್", "ಯ್", "ಅ"]) == "ರ್ಯ"
    assert compose_kannada_aksharas(["ಕ್", "ಷ್", "ಅ"]) == "ಕ್ಷ"
    assert compose_kannada_aksharas(["ಜ್", "ಞ್", "ಆ"]) == "ಜ್ಞಾ"

    # Combining marks: anusvara (ಂ) and visarga (ಃ)
    assert compose_kannada_aksharas(["ಮ್", "ಅ", "ಂ", "ಗ್", "ಅ", "ಳ್" if False else "ಲ್", "ಅ"]) == "ಮಂಗಲ"
    assert compose_kannada_aksharas(["ನ್", "ಅ", "ಮ್", "ಅ", "ಃ"]) == "ನಮಃ"

    # ZWNJ stripped cleanly when joining consonant+virama + vowel
    assert compose_kannada_aksharas(["ಮ್\u200c", "ಅ", "ಹ್\u200c", "ಆ"]) == "ಮಹಾ"


@pytest.mark.unit
def test_full_siri_bhoovalaya_adhyaya1_verse1_sequence_and_segment_break():
    # Verified numeric sequence from Cakra 1 (PDF p.2) starting at (1, 14):
    # 1, 58, 38, 1, 52, 1, 60, 2, 48, 54, 2, 43, 4, 60, 2, 54, 53, 1
    nums = [1, 58, 38, 1, 52, 1, 60, 2, 48, 54, 2, 43, 4, 60, 2, 54, 53, 1]
    tokens = [REFERENCE_BY_NUMBER[n].kannada for n in nums]
    composed = compose_kannada_aksharas(tokens)
    assert composed == "ಅಷ್ಟಮಹಾಪ್ರಾತಿಹಾರ್ಯ"
    val = validate_kannada_unicode(composed)
    assert val["is_valid"] is True
    assert val["nfc_normalized"] is True

    # Segment break (None) from invalid/out-of-domain cell (e.g. 0 or 280) MUST NOT leak [?280] or [?0]
    # and MUST NOT join consonant+virama across the boundary!
    with_break = compose_kannada_aksharas(["ವ್", None, "ಅ", "ಭ್", "ಅ"])
    assert with_break == "ವ್ ಅಭ"
    assert "[?" not in with_break
    assert validate_kannada_unicode(with_break)["is_valid"] is True


@pytest.mark.unit
def test_unicode_validator_catches_placeholders_and_malformed_marks():
    assert validate_kannada_unicode("ಅಷ್ಟ[?280]ಭವದಿ")["is_valid"] is False
    assert validate_kannada_unicode("ಅಷ್ಟ[?0]ಭವದಿ")["is_valid"] is False
    assert validate_kannada_unicode("\u0cbeಕ")["is_valid"] is False  # orphan leading matra
    assert validate_kannada_unicode("ಕ್\u0ccdಕ")["is_valid"] is False  # double virama
