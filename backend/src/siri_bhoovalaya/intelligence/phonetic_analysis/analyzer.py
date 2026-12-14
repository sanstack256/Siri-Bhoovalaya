"""Phonetic & Lexical Discovery Engine grounded strictly in the verified 64 Mūla Varṇa table.

Preserves original decoded Kannada text untouched while computing normalized phonetic units,
articulatory class sequences, syllabic CV patterns, common prefixes/suffixes, and Halagannada
phonological comparison keys (e.g. nasal-virama ನ್/ಮ್ <-> anusvara ಂ, vocalic ಋ <-> ರ್/ರು,
diphthong ಐ <-> ಅಯ್).
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from siri_bhoovalaya.decode.kannada_composer import REFERENCE_BY_NUMBER

# Phonological articulatory class tags for the 64 verified Mūla Varṇas (p. 38)
_CONSONANT_PLACE_CLASSES: dict[int, str] = {
    28: "VELAR", 29: "VELAR", 30: "VELAR", 31: "VELAR", 32: "NASAL",
    33: "PALATAL", 34: "PALATAL", 35: "PALATAL", 36: "PALATAL", 37: "NASAL",
    38: "RETROFLEX", 39: "RETROFLEX", 40: "RETROFLEX", 41: "RETROFLEX", 42: "NASAL",
    43: "DENTAL", 44: "DENTAL", 45: "DENTAL", 46: "DENTAL", 47: "NASAL",
    48: "LABIAL", 49: "LABIAL", 50: "LABIAL", 51: "LABIAL", 52: "NASAL",
    53: "APPROX", 54: "LIQUID", 55: "LIQUID", 56: "APPROX",
    57: "SIBILANT", 58: "SIBILANT", 59: "SIBILANT", 60: "GLOTTAL",
    13: "LIQUID", 14: "LIQUID", 15: "LIQUID",
}


def normalize_numeric_sequence_to_phonetic(numeric_sequence: list[int]) -> dict[str, Any]:
    """Convert verified 1–64 numeric sequence into normalized phonetic tokens, articulatory classes, and CV rhythm."""
    phonetic_tokens: list[str] = []
    mula_varnas: list[str] = []
    articulatory_classes: list[str] = []
    cv_pattern: list[str] = []

    for n in numeric_sequence:
        entry = REFERENCE_BY_NUMBER.get(n)
        if entry is None:
            phonetic_tokens.append("?")
            mula_varnas.append("?")
            articulatory_classes.append("UNKNOWN")
            cv_pattern.append("?")
            continue

        mula_varnas.append(entry.kannada)
        phon = entry.transliteration.lower().strip()
        # Normalize pluta/long-short vowel markers for phonological comparison while keeping exact raw tokens separate
        phon_norm = phon.rstrip("23")
        phonetic_tokens.append(phon_norm)

        if entry.category == "VOWEL":
            articulatory_classes.append("VOWEL")
            cv_pattern.append("V")
        elif entry.category == "CONSONANT":
            articulatory_classes.append(_CONSONANT_PLACE_CLASSES.get(n, "CONSONANT"))
            cv_pattern.append("C")
        else:
            articulatory_classes.append("YOGAVAHA")
            cv_pattern.append("Y")

    # Segment into syllabic CV units (C* V Y?)
    syllables: list[str] = []
    cur: list[str] = []
    for tok, cv in zip(phonetic_tokens, cv_pattern):
        cur.append(tok)
        if cv in ("V", "Y"):
            syllables.append("".join(cur))
            cur = []
    if cur:
        syllables.append("".join(cur))

    # Detect repeated phonetic 3-grams within the sequence
    tri_counts = Counter(
        tuple(phonetic_tokens[i : i + 3]) for i in range(max(0, len(phonetic_tokens) - 2))
    )
    repeated_trigrams = [
        {"phonetic_ngram": list(k), "count": v}
        for k, v in tri_counts.most_common(8)
        if v >= 2
    ]

    return {
        "mula_varna_sequence": mula_varnas,
        "normalized_phonetic_tokens": phonetic_tokens,
        "normalized_phonetic_string": "-".join(phonetic_tokens),
        "articulatory_classes": articulatory_classes,
        "syllables": syllables,
        "cv_pattern": "".join(cv_pattern),
        "repeated_internal_trigrams": repeated_trigrams,
    }


def extract_morphological_affix_profile(words: list[dict[str, Any]]) -> dict[str, Any]:
    """Extract attested Old Kannada / Sanskrit grammatical endings, case markers, and compound prefixes."""
    suffix_markers: list[str] = []
    prefix_markers: list[str] = []
    pos_sequence: list[str] = []

    for w in words:
        if w.get("evidence_status") == "UNRESOLVED_NO_HISTORICAL_ATTESTATION":
            continue
        orig = str(w.get("original_form") or w.get("original_word") or "")
        pos = str(w.get("part_of_speech") or "").split("/")[0].strip().lower()
        if pos:
            pos_sequence.append(pos)

        if orig.endswith(("ದಿನ್ದ", "ದಿಂದ", "ಇನ್ದ")):
            suffix_markers.append("-inda (instrumental)")
        elif orig.endswith(("ದೊಳು", "ದೊಳಗೆ", "ದೊಳಾ", "ಗಳೋಳ್", "ದೋಳ್", "ೊಳು")):
            suffix_markers.append("-oḷ/-doḷu (locative)")
        elif orig.endswith(("ಗೆರಗುವೆನು", "ವೆನು")):
            suffix_markers.append("-venu (1st-sg verb)")
        elif orig.endswith(("ಗೆ", "ಇಗೆ")):
            suffix_markers.append("-ge (dative)")
        elif orig.endswith(("ಪಾಗ", "ದಾಗ", "ಆಗ")):
            suffix_markers.append("-āga (temporal)")
        elif orig.endswith(("ದ", "ಯ")):
            suffix_markers.append("-da/-ya (genitive)")

        lemma = str(w.get("candidate_lemma") or w.get("lemma") or "")
        if lemma in ("ಅಷ್ಟನ್", "ಅಷ್ಟಮ", "ಮಹತ್", "ಸಕಲ", "ನವ", "ವಿಮಲ", "ಸಿರಿ"):
            prefix_markers.append(lemma)

    return {
        "suffix_markers": sorted(set(suffix_markers)),
        "suffix_counts": dict(Counter(suffix_markers)),
        "prefix_markers": sorted(set(prefix_markers)),
        "pos_sequence": pos_sequence,
    }
