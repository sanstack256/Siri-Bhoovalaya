"""Source-grounded Siri Bhoovalaya 1–64 Kannada Symbol Table, Domain Validation & Unicode Composer.

All 64 symbol mappings are transcribed directly from the supplied reference PDF:
  File: WhatsApp Image 2026-12-13 at 19.49.pdf (SHA-256: 44f67b073094d200678dae1df4dd93eadfd7bead0524fb6bca7faddea6fdf023)
  Page: PDF page 1 / Printed page 38 — Heading: "64 ಸಂಖ್ಯೆಗಳಲ್ಲಿ ಅಕ್ಷರಗಳು"

Strict decoding integrity rules:
  - Supported numeric symbol domain is strictly 1..64.
  - Out-of-domain values (e.g., 0, 83, 280), empty cells, or unmapped values are NEVER silently
    converted into Kannada characters and NEVER injected as diagnostic placeholders ([?280], [?0], [?])
    into the original-language Kannada text.
  - Invalid/unresolved tokens act as clean segment boundaries and are returned separately in
    structured decoding diagnostics with exact traversal step and (row, col) matrix coordinates.
  - Orthographic composition follows Unicode Kannada (U+0C80–U+0CFF) NFC normalization rules.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata
import uuid
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.knowledge_models import NumericPhoneticMapping, Source

REFERENCE_PDF_SHA256 = "44f67b073094d200678dae1df4dd93eadfd7bead0524fb6bca7faddea6fdf023"
REFERENCE_1_64_SOURCE_ID = "src-ref-pdf-p1-1-64-table"

VALID_NUMERIC_MIN = 1
VALID_NUMERIC_MAX = 64

VIRAMA = "\u0ccd"
ZWNJ = "\u200c"
ZWJ = "\u200d"

# Unicode Kannada combining mark ranges for validation
_KANNADA_MATRA_RANGE = set(range(0x0CBE, 0x0CCD)) | {0x0CD5, 0x0CD6, 0x0CE2, 0x0CE3}
_KANNADA_YOGAVAHA_SET = {0x0C82, 0x0C83, 0x0CF1, 0x0CF2}
_KANNADA_CONSONANT_RANGE = set(range(0x0C95, 0x0CBA))
_DIAGNOSTIC_PLACEHOLDER_RE = re.compile(r"\[\?[^\]]*\]|\[EMPTY\]|\[UNMAPPED\]")


@dataclass(frozen=True)
class ReferenceSymbolEntry:
    numeric_value: int
    kannada: str
    transliteration: str
    category: str  # VOWEL | CONSONANT | YOGAVAHA


# Exact 64 entries from PDF page 1 / printed page 38 ("64 ಸಂಖ್ಯೆಗಳಲ್ಲಿ ಅಕ್ಷರಗಳು")
REFERENCE_1_64_SYMBOL_TABLE: tuple[ReferenceSymbolEntry, ...] = (
    # Swaras (Vowels 1–27: Hrasva, Dirgha, Pluta)
    ReferenceSymbolEntry(1, "ಅ", "a", "VOWEL"),
    ReferenceSymbolEntry(2, "ಆ", "ā", "VOWEL"),
    ReferenceSymbolEntry(3, "ಆ೩", "ā3", "VOWEL"),
    ReferenceSymbolEntry(4, "ಇ", "i", "VOWEL"),
    ReferenceSymbolEntry(5, "ಈ", "ī", "VOWEL"),
    ReferenceSymbolEntry(6, "ಈ೩", "ī3", "VOWEL"),
    ReferenceSymbolEntry(7, "ಉ", "u", "VOWEL"),
    ReferenceSymbolEntry(8, "ಊ", "ū", "VOWEL"),
    ReferenceSymbolEntry(9, "ಊ೩", "ū3", "VOWEL"),
    ReferenceSymbolEntry(10, "ಋ", "ṛ", "VOWEL"),
    ReferenceSymbolEntry(11, "ೠ", "ṝ", "VOWEL"),
    ReferenceSymbolEntry(12, "ೠ೩", "ṝ3", "VOWEL"),
    ReferenceSymbolEntry(13, "ಌ", "ḷ", "VOWEL"),
    ReferenceSymbolEntry(14, "ೡ", "ḹ", "VOWEL"),
    ReferenceSymbolEntry(15, "ೡ೩", "ḹ3", "VOWEL"),
    ReferenceSymbolEntry(16, "ಎ", "e", "VOWEL"),
    ReferenceSymbolEntry(17, "ಏ", "ē", "VOWEL"),
    ReferenceSymbolEntry(18, "ಏ೩", "ē3", "VOWEL"),
    ReferenceSymbolEntry(19, "ಐ", "ai", "VOWEL"),
    ReferenceSymbolEntry(20, "ಐ೨", "ai2", "VOWEL"),
    ReferenceSymbolEntry(21, "ಐ೩", "ai3", "VOWEL"),
    ReferenceSymbolEntry(22, "ಒ", "o", "VOWEL"),
    ReferenceSymbolEntry(23, "ಓ", "ō", "VOWEL"),
    ReferenceSymbolEntry(24, "ಓ೩", "ō3", "VOWEL"),
    ReferenceSymbolEntry(25, "ಔ", "au", "VOWEL"),
    ReferenceSymbolEntry(26, "ಔ೨", "au2", "VOWEL"),
    ReferenceSymbolEntry(27, "ಔ೩", "au3", "VOWEL"),
    # Vyanjanas (Consonants 28–60 with virama)
    ReferenceSymbolEntry(28, "ಕ್", "k", "CONSONANT"),
    ReferenceSymbolEntry(29, "ಖ್", "kh", "CONSONANT"),
    ReferenceSymbolEntry(30, "ಗ್", "g", "CONSONANT"),
    ReferenceSymbolEntry(31, "ಘ್", "gh", "CONSONANT"),
    ReferenceSymbolEntry(32, "ಙ್", "ṅ", "CONSONANT"),
    ReferenceSymbolEntry(33, "ಚ್", "c", "CONSONANT"),
    ReferenceSymbolEntry(34, "ಛ್", "ch", "CONSONANT"),
    ReferenceSymbolEntry(35, "ಜ್", "j", "CONSONANT"),
    ReferenceSymbolEntry(36, "ಝ್", "jh", "CONSONANT"),
    ReferenceSymbolEntry(37, "ಞ್", "ñ", "CONSONANT"),
    ReferenceSymbolEntry(38, "ಟ್", "ṭ", "CONSONANT"),
    ReferenceSymbolEntry(39, "ಠ್", "ṭh", "CONSONANT"),
    ReferenceSymbolEntry(40, "ಡ್", "ḍ", "CONSONANT"),
    ReferenceSymbolEntry(41, "ಢ್", "ḍh", "CONSONANT"),
    ReferenceSymbolEntry(42, "ಣ್", "ṇ", "CONSONANT"),
    ReferenceSymbolEntry(43, "ತ್", "t", "CONSONANT"),
    ReferenceSymbolEntry(44, "ಥ್", "th", "CONSONANT"),
    ReferenceSymbolEntry(45, "ದ್", "d", "CONSONANT"),
    ReferenceSymbolEntry(46, "ಧ್", "dh", "CONSONANT"),
    ReferenceSymbolEntry(47, "ನ್", "n", "CONSONANT"),
    ReferenceSymbolEntry(48, "ಪ್", "p", "CONSONANT"),
    ReferenceSymbolEntry(49, "ಫ್", "ph", "CONSONANT"),
    ReferenceSymbolEntry(50, "ಬ್", "b", "CONSONANT"),
    ReferenceSymbolEntry(51, "ಭ್", "bh", "CONSONANT"),
    ReferenceSymbolEntry(52, "ಮ್", "m", "CONSONANT"),
    ReferenceSymbolEntry(53, "ಯ್", "y", "CONSONANT"),
    ReferenceSymbolEntry(54, "ರ್", "r", "CONSONANT"),
    ReferenceSymbolEntry(55, "ಲ್", "l", "CONSONANT"),
    ReferenceSymbolEntry(56, "ವ್", "v", "CONSONANT"),
    ReferenceSymbolEntry(57, "ಶ್", "ś", "CONSONANT"),
    ReferenceSymbolEntry(58, "ಷ್", "ṣ", "CONSONANT"),
    ReferenceSymbolEntry(59, "ಸ್", "s", "CONSONANT"),
    ReferenceSymbolEntry(60, "ಹ್", "h", "CONSONANT"),
    # Yogavahas (61–64)
    ReferenceSymbolEntry(61, "ಂ", "ṃ", "YOGAVAHA"),
    ReferenceSymbolEntry(62, "ಃ", "ḥ", "YOGAVAHA"),
    ReferenceSymbolEntry(63, "ೱ", "ẖ", "YOGAVAHA"),
    ReferenceSymbolEntry(64, "ೲ", "ḫ", "YOGAVAHA"),
)

REFERENCE_BY_NUMBER: dict[int, ReferenceSymbolEntry] = {
    entry.numeric_value: entry for entry in REFERENCE_1_64_SYMBOL_TABLE
}

# Independent Kannada vowel -> dependent matra (vowel sign) when following consonant+virama
_INDEPENDENT_VOWEL_TO_MATRA: dict[str, str] = {
    "ಅ": "",       # inherent 'a' drops virama
    "ಆ": "\u0cbe",  # ಾ
    "ಆ೩": "\u0cbe೩",
    "ಇ": "\u0cbf",  # ಿ
    "ಈ": "\u0cc0",  # ೀ
    "ಈ೩": "\u0cc0೩",
    "ಉ": "\u0cc1",  # ು
    "ಊ": "\u0cc2",  # ೂ
    "ಊ೩": "\u0cc2೩",
    "ಋ": "\u0cc3",  # ೃ
    "ೠ": "\u0cc4",  # ೄ
    "ೠ೩": "\u0cc4೩",
    "ಌ": "\u0ce2",  # ೢ
    "ೡ": "\u0ce3",  # ೣ
    "ೡ೩": "\u0ce3೩",
    "ಎ": "\u0cc6",  # ೆ
    "ಏ": "\u0cc7",  # ೇ
    "ಏ೩": "\u0cc7೩",
    "ಐ": "\u0cc8",  # ೈ
    "ಐ೨": "\u0cc8೨",
    "ಐ೩": "\u0cc8೩",
    "ಒ": "\u0cca",  # ೊ
    "ಓ": "\u0ccb",  # ೋ
    "ಓ೩": "\u0ccb೩",
    "ಔ": "\u0ccc",  # ೌ
    "ಔ೨": "\u0ccc೨",
    "ಔ೩": "\u0ccc೩",
}


def is_valid_numeric_symbol(num: int) -> bool:
    """Return True iff `num` lies within the supported 1..64 Siri Bhoovalaya symbol domain."""
    return VALID_NUMERIC_MIN <= num <= VALID_NUMERIC_MAX


def compose_kannada_aksharas(tokens: list[str | None]) -> str:
    """Deterministically compose Kannada consonant+virama and vowel tokens into NFC Unicode Kannada.

    A `None` entry represents an unresolved/invalid/empty source cell and acts as a clean segment
    boundary (single space) so that:
      1. A consonant+virama preceding an invalid cell NEVER illegally joins with a vowel after it.
      2. No diagnostic placeholder ([?280], [?0], [?]) ever leaks into original-language text.
    """
    segments: list[str] = []
    cur: list[str] = []

    for raw_tok in tokens:
        if raw_tok is None:
            if cur:
                segments.append("".join(cur))
                cur = []
            continue

        tok = unicodedata.normalize("NFC", raw_tok).strip()
        if not tok:
            if cur:
                segments.append("".join(cur))
                cur = []
            continue

        # Normalize explicit ZWNJ/ZWJ after virama only when forming a vowel matra or conjunct
        prev_clean = cur[-1].rstrip(ZWNJ + ZWJ) if cur else ""
        tok_no_joiner = tok.replace(ZWNJ, "").replace(ZWJ, "")

        if cur and prev_clean.endswith(VIRAMA) and tok_no_joiner in _INDEPENDENT_VOWEL_TO_MATRA:
            # Consonant + virama + independent vowel -> Consonant + dependent matra (or inherent 'a')
            matra = _INDEPENDENT_VOWEL_TO_MATRA[tok_no_joiner]
            cur[-1] = prev_clean[:-1] + matra
        elif cur and prev_clean.endswith(VIRAMA) and tok_no_joiner and ord(tok_no_joiner[0]) in _KANNADA_CONSONANT_RANGE:
            # Consonant + virama + consonant -> Kannada conjunct cluster (strip ZWNJ so HarfBuzz shapes ottakshara)
            cur[-1] = prev_clean
            cur.append(tok_no_joiner)
        else:
            cur.append(tok_no_joiner)

    if cur:
        segments.append("".join(cur))

    return unicodedata.normalize("NFC", " ".join(segments))


def validate_kannada_unicode(text: str) -> dict:
    """Validate that composed original-language Kannada text is well-formed NFC Unicode.

    Checks:
      - Unicode NFC normalization.
      - Zero diagnostic placeholders ([?280], [?0], [?], [EMPTY], [UNMAPPED]).
      - Zero U+FFFD replacement characters or ASCII control characters.
      - Valid combining-mark ordering (no orphan dependent vowel signs, no double virama).
    """
    issues: list[str] = []
    nfc_ok = text == unicodedata.normalize("NFC", text)
    if not nfc_ok:
        issues.append("Text is not in Unicode NFC normal form.")

    if _DIAGNOSTIC_PLACEHOLDER_RE.search(text):
        issues.append("Diagnostic placeholder token detected inside original-language text.")

    if "\ufffd" in text:
        issues.append("Unicode replacement character (U+FFFD) detected.")

    prev_cp: int | None = None
    for idx, ch in enumerate(text):
        cp = ord(ch)
        if cp < 0x20 and ch not in ("\n", "\r", "\t"):
            issues.append(f"Control character U+{cp:04X} at index {idx}.")
        if cp in _KANNADA_MATRA_RANGE:
            if prev_cp is None or prev_cp == 0x20 or prev_cp in _KANNADA_MATRA_RANGE or prev_cp == ord(VIRAMA):
                issues.append(
                    f"Malformed Kannada dependent vowel sign U+{cp:04X} at index {idx} "
                    f"(preceded by {f'U+{prev_cp:04X}' if prev_cp is not None else 'START'})."
                )
        if cp == ord(VIRAMA):
            if prev_cp is None or prev_cp == 0x20 or prev_cp == ord(VIRAMA):
                issues.append(f"Malformed Kannada virama U+0CCD at index {idx}.")
        prev_cp = cp

    return {
        "is_valid": len(issues) == 0,
        "nfc_normalized": nfc_ok,
        "char_count": len(text),
        "issues": issues,
        "codepoints_sample": [f"U+{ord(c):04X}" for c in text[:24]],
    }


def seed_reference_1_64_mappings(db: Session) -> dict:
    """Idempotently seed all 64 source-verified symbol mappings from PDF p.1 (printed p.38) into PostgreSQL."""
    src = db.query(Source).filter(Source.id == REFERENCE_1_64_SOURCE_ID).first()
    if src is None:
        src = Source(
            id=REFERENCE_1_64_SOURCE_ID,
            source_type="PRIMARY_REFERENCE_PDF",
            source_category="PRIMARY_EVIDENCE",
            title="Siri Bhoovalaya Reference PDF — 64 ಸಂಖ್ಯೆಗಳಲ್ಲಿ ಅಕ್ಷರಗಳು (PDF p.1 / Printed p.38)",
            author="Kumudendu Muni (Reference PDF supplied)",
            language="Kannada",
            catalogue_identifier=f"sha256:{REFERENCE_PDF_SHA256}",
            page_range="PDF page 1 / Printed page 38",
            source_quality="TIER_A",
            verification_status="VERIFIED",
        )
        db.add(src)
        db.flush()

    created = 0
    existing_nums = {
        row[0]
        for row in db.query(NumericPhoneticMapping.numeric_value)
        .filter(
            NumericPhoneticMapping.source_id == REFERENCE_1_64_SOURCE_ID,
            NumericPhoneticMapping.review_status == "APPROVED",
        )
        .all()
    }

    for entry in REFERENCE_1_64_SYMBOL_TABLE:
        if entry.numeric_value in existing_nums:
            continue
        db.add(
            NumericPhoneticMapping(
                id=str(uuid.uuid4()),
                numeric_value=entry.numeric_value,
                transliteration=entry.transliteration,
                orthographic_representation=entry.kannada,
                mapping_type="ONE_TO_ONE",
                applicable_context=f"Siri Bhoovalaya 1-64 reference table (PDF p.1 / printed p.38, {entry.category})",
                source_id=REFERENCE_1_64_SOURCE_ID,
                page_or_folio="PDF p.1 / Printed p.38",
                confidence_methodology="DIRECT_VISUAL_TRANSCRIPTION_FROM_PRIMARY_PDF",
                review_status="APPROVED",
                reviewer_id="source_pdf_p1_printed_p38",
                version=1,
            )
        )
        created += 1

    if created > 0:
        db.commit()
    return {"source_id": REFERENCE_1_64_SOURCE_ID, "created": created, "total": len(REFERENCE_1_64_SYMBOL_TABLE)}
