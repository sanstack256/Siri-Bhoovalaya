"""Source-grounded Siri Bhoovalaya 1–64 Kannada Symbol Table, Domain Validation & Unicode Composer.

All 64 symbol mappings are loaded from the source-verified specification transcribed directly from:
  - WhatsApp Image 2026-12-13 at 19.50.13 (3).webp (Printed page 38 — Heading: "64 ಸಂಖ್ಯೆಗಳಲ್ಲಿ ಅಕ್ಷರಗಳು")
  - Cross-checked against WhatsApp Image 2026-12-13 at 19.49.pdf (SHA-256: 44f67b073094d200678dae1df4dd93eadfd7bead0524fb6bca7faddea6fdf023, PDF p.1)

Critical source-verified correction (v2.0):
  - Slots 13, 14, 15 in the p.38 table print retroflex lateral consonant `ಳ್` (U+0CB3 U+0CCD),
    `ಳ್೨` (U+0CB3 U+0CCD U+0CE8), and `ಳ್೩` (U+0CB3 U+0CCD U+0CE9) — NOT vocalic `ಌ`/`ೡ`.
  - Treating #13 (`ಳ್`) as a Kannada consonant accurately composes Old Kannada words such as
    `ಒಳು` (oḷu), `ಪೇಳ್ದ` (pēḷda), and `ಳೋ` (ḷō).

Strict decoding integrity rules:
  - Supported numeric symbol domain is strictly 1..64.
  - Out-of-domain values (e.g., 0, 82, 83, 88, 280), empty cells, or unmapped values are NEVER silently
    converted into Kannada characters and NEVER injected as diagnostic placeholders ([?280], [?0], [?])
    into the original-language Kannada text.
  - Invalid/unresolved tokens act as clean segment boundaries and are returned separately in
    structured decoding diagnostics with exact Part 9 error category, traversal step, and (row, col).
  - Orthographic composition produces exact cell-by-cell provenance (`character_trace`) connecting
    every displayed Kannada akshara to its originating traversal step(s), matrix coordinate(s),
    numeric value(s), mapping ID(s), and Unicode code points.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata
import uuid
from typing import Any

from sqlalchemy.orm import Session

from siri_bhoovalaya.db.knowledge_models import NumericPhoneticMapping, Source
from siri_bhoovalaya.decoder.specifications.traversal_registry import get_symbol_table_64

REFERENCE_PDF_SHA256 = "44f67b073094d200678dae1df4dd93eadfd7bead0524fb6bca7faddea6fdf023"
REFERENCE_1_64_SOURCE_ID = "src-ref-pdf-p1-1-64-table"
SYMBOL_TABLE_VERSION = "symbol-table-64-v2.0"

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

# Rare pluta / yogavaha numeric IDs (Category F — legitimate special symbols; flagged if unreviewed OCR)
SPECIAL_RARE_SYMBOL_IDS: frozenset[int] = frozenset({3, 6, 9, 12, 14, 15, 18, 20, 21, 24, 26, 27, 61, 62, 63, 64})


@dataclass(frozen=True)
class ReferenceSymbolEntry:
    numeric_value: int
    kannada: str
    transliteration: str
    category: str  # VOWEL | CONSONANT | YOGAVAHA
    source_appearance: str = ""
    description: str = ""
    verification_status: str = "SOURCE_VERIFIED"
    unicode_codepoints: tuple[str, ...] = ()


def _build_symbol_table() -> tuple[ReferenceSymbolEntry, ...]:
    spec = get_symbol_table_64()
    entries: list[ReferenceSymbolEntry] = []
    for item in spec["entries"]:
        nfc = unicodedata.normalize("NFC", item["nfc_form"])
        entries.append(
            ReferenceSymbolEntry(
                numeric_value=int(item["numeric_id"]),
                kannada=nfc,
                transliteration=str(item["transliteration"]),
                category=str(item["category"]),
                source_appearance=str(item.get("source_appearance", nfc)),
                description=str(item.get("description", "")),
                verification_status=str(item.get("verification_status", "SOURCE_VERIFIED")),
                unicode_codepoints=tuple(item.get("unicode_codepoints", [f"U+{ord(c):04X}" for c in nfc])),
            )
        )
    return tuple(entries)


REFERENCE_1_64_SYMBOL_TABLE: tuple[ReferenceSymbolEntry, ...] = _build_symbol_table()

REFERENCE_BY_NUMBER: dict[int, ReferenceSymbolEntry] = {
    entry.numeric_value: entry for entry in REFERENCE_1_64_SYMBOL_TABLE
}

# Independent Kannada vowel -> dependent matra (vowel sign) when following consonant+virama.
# NOTE: #13..#15 are retroflex consonants ಳ್ / ಳ್೨ / ಳ್೩ (NOT vowels) and therefore NOT in this matra table!
_INDEPENDENT_VOWEL_TO_MATRA: dict[str, str] = {
    "ಅ": "",        # inherent 'a' drops virama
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
    composed, _ = compose_kannada_aksharas_with_trace(
        [{"step": idx, "decoded_character": tok} for idx, tok in enumerate(tokens, start=1)]
    )
    return composed


def compose_kannada_aksharas_with_trace(
    path_steps: list[dict[str, Any]],
) -> tuple[str, list[dict[str, Any]]]:
    """Compose Kannada NFC text while retaining exact cell-by-cell provenance for every akshara.

    Each returned item in `character_trace` maps one rendered Kannada syllable/akshara (or space
    segment boundary) directly back to its originating traversal step(s), matrix coordinate(s),
    numeric symbol value(s), mapping ID(s), phonetic unit(s), and Unicode code points.
    """
    # Build segments of akshara clusters; each cluster holds its composed text + originating steps
    segments: list[list[dict[str, Any]]] = []
    cur_clusters: list[dict[str, Any]] = []

    def _step_meta(st: dict[str, Any]) -> dict[str, Any]:
        return {
            "step": st.get("step"),
            "row": st.get("row"),
            "col": st.get("col"),
            "value": st.get("value"),
            "mapping_id": st.get("mapping_id"),
            "phonetic_unit": st.get("phonetic_unit"),
            "decoded_character": st.get("decoded_character"),
        }

    for st in path_steps:
        raw_list = st.get("decoded_tokens")
        if raw_list is not None:
            step_tokens = list(raw_list)
        else:
            raw_tok = st.get("decoded_character")
            step_tokens = [raw_tok] if raw_tok is not None else [None]

        for raw_tok in step_tokens:
            if raw_tok is None:
                if cur_clusters:
                    segments.append(cur_clusters)
                    cur_clusters = []
                continue

            tok = unicodedata.normalize("NFC", str(raw_tok)).strip()
            if not tok:
                if cur_clusters:
                    segments.append(cur_clusters)
                    cur_clusters = []
                continue

            prev_clean = cur_clusters[-1]["text"].rstrip(ZWNJ + ZWJ) if cur_clusters else ""
            tok_no_joiner = tok.replace(ZWNJ, "").replace(ZWJ, "")
            meta = _step_meta(st)

            if cur_clusters and prev_clean.endswith(VIRAMA) and tok_no_joiner in _INDEPENDENT_VOWEL_TO_MATRA:
                # Consonant + virama + independent vowel -> Consonant + dependent matra (or inherent 'a')
                matra = _INDEPENDENT_VOWEL_TO_MATRA[tok_no_joiner]
                cur_clusters[-1]["text"] = prev_clean[:-1] + matra
                cur_clusters[-1]["steps"].append(meta)
            elif (
                cur_clusters
                and prev_clean.endswith(VIRAMA)
                and tok_no_joiner
                and ord(tok_no_joiner[0]) in _KANNADA_CONSONANT_RANGE
            ):
                # Consonant + virama + consonant -> Kannada conjunct cluster (strip ZWNJ so HarfBuzz shapes ottakshara)
                cur_clusters[-1]["text"] = prev_clean + tok_no_joiner
                cur_clusters[-1]["steps"].append(meta)
            elif (
                cur_clusters
                and tok_no_joiner
                and len(tok_no_joiner) == 1
                and ord(tok_no_joiner[0]) in _KANNADA_YOGAVAHA_SET
            ):
                # Attach yogavaha (ಂ, ಃ, ೱ, ೲ) to the current syllable cluster
                cur_clusters[-1]["text"] = cur_clusters[-1]["text"] + tok_no_joiner
                cur_clusters[-1]["steps"].append(meta)
            else:
                cur_clusters.append({"text": tok_no_joiner, "steps": [meta]})

    if cur_clusters:
        segments.append(cur_clusters)

    trace_spans: list[dict[str, Any]] = []
    text_parts: list[str] = []
    char_offset = 0
    span_idx = 0

    for seg_i, seg_clusters in enumerate(segments):
        if seg_i > 0:
            text_parts.append(" ")
            trace_spans.append(
                {
                    "span_index": span_idx,
                    "text": " ",
                    "is_segment_break": True,
                    "char_start": char_offset,
                    "char_end": char_offset + 1,
                    "unicode_codepoints": ["U+0020"],
                    "source_steps": [],
                    "source_coords": [],
                    "source_values": [],
                    "mapping_ids": [],
                    "phonetic_units": [],
                }
            )
            char_offset += 1
            span_idx += 1

        for cl in seg_clusters:
            nfc_text = unicodedata.normalize("NFC", cl["text"])
            text_parts.append(nfc_text)
            steps_meta = cl["steps"]
            trace_spans.append(
                {
                    "span_index": span_idx,
                    "text": nfc_text,
                    "is_segment_break": False,
                    "char_start": char_offset,
                    "char_end": char_offset + len(nfc_text),
                    "unicode_codepoints": [f"U+{ord(ch):04X}" for ch in nfc_text],
                    "source_steps": [m["step"] for m in steps_meta if m.get("step") is not None],
                    "source_coords": [
                        {"row": m["row"], "col": m["col"]}
                        for m in steps_meta
                        if m.get("row") is not None and m.get("col") is not None
                    ],
                    "source_values": [m["value"] for m in steps_meta if m.get("value") is not None],
                    "mapping_ids": [m["mapping_id"] for m in steps_meta if m.get("mapping_id") is not None],
                    "phonetic_units": [m["phonetic_unit"] for m in steps_meta if m.get("phonetic_unit") is not None],
                }
            )
            char_offset += len(nfc_text)
            span_idx += 1

    composed_nfc = unicodedata.normalize("NFC", "".join(text_parts))
    return composed_nfc, trace_spans


def validate_kannada_unicode(text: str) -> dict[str, Any]:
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
        "symbol_table_version": SYMBOL_TABLE_VERSION,
    }


def seed_reference_1_64_mappings(db: Session) -> dict[str, Any]:
    """Idempotently seed & reconcile all 64 source-verified symbol mappings from p.38 into PostgreSQL.

    If an older version of an entry (such as #13 ಌ -> ಳ್, #14 ೡ -> ಳ್೨, #15 ೡ೩ -> ಳ್೩) exists,
    creates a new approved version (`version + 1`) while preserving historical records cleanly.
    """
    src = db.query(Source).filter(Source.id == REFERENCE_1_64_SOURCE_ID).first()
    if src is None:
        src = Source(
            id=REFERENCE_1_64_SOURCE_ID,
            source_type="PRIMARY_REFERENCE_PDF",
            source_category="PRIMARY_EVIDENCE",
            title="Siri Bhoovalaya Reference — 64 ಸಂಖ್ಯೆಗಳಲ್ಲಿ ಅಕ್ಷರಗಳು (Printed p.38 / PDF p.1)",
            author="Kumudendu Muni (Reference photograph & PDF supplied)",
            language="Kannada",
            catalogue_identifier=f"sha256:{REFERENCE_PDF_SHA256}",
            page_range="Printed page 38 / PDF page 1",
            source_quality="TIER_A",
            verification_status="VERIFIED",
        )
        db.add(src)
        db.flush()

    created = 0
    upgraded = 0
    latest_by_num: dict[int, NumericPhoneticMapping] = {}
    for row in (
        db.query(NumericPhoneticMapping)
        .filter(
            NumericPhoneticMapping.source_id == REFERENCE_1_64_SOURCE_ID,
            NumericPhoneticMapping.review_status == "APPROVED",
        )
        .order_by(NumericPhoneticMapping.version.desc())
        .all()
    ):
        if row.numeric_value not in latest_by_num:
            latest_by_num[row.numeric_value] = row

    for entry in REFERENCE_1_64_SYMBOL_TABLE:
        prev = latest_by_num.get(entry.numeric_value)
        if prev is not None:
            if (
                prev.orthographic_representation == entry.kannada
                and prev.transliteration == entry.transliteration
            ):
                continue
            # Supersede older version without destructively deleting historical record
            prev.review_status = "SUPERSEDED"
            next_version = int(prev.version or 1) + 1
            upgraded += 1
        else:
            next_version = 1
            created += 1

        db.add(
            NumericPhoneticMapping(
                id=str(uuid.uuid4()),
                numeric_value=entry.numeric_value,
                transliteration=entry.transliteration,
                orthographic_representation=entry.kannada,
                mapping_type="ONE_TO_ONE",
                applicable_context=(
                    f"Siri Bhoovalaya 64-symbol reference p.38 ({entry.category}) — "
                    f"{entry.description or entry.source_appearance}"
                ),
                source_id=REFERENCE_1_64_SOURCE_ID,
                page_or_folio="Printed p.38 / PDF p.1",
                confidence_methodology="DIRECT_HIGH_RES_VISUAL_VERIFICATION_P38",
                review_status="APPROVED",
                reviewer_id="source_p38_verified_v2",
                version=next_version,
            )
        )

    if created > 0 or upgraded > 0:
        db.commit()
    return {
        "source_id": REFERENCE_1_64_SOURCE_ID,
        "symbol_table_version": SYMBOL_TABLE_VERSION,
        "created": created,
        "upgraded": upgraded,
        "total": len(REFERENCE_1_64_SYMBOL_TABLE),
    }
