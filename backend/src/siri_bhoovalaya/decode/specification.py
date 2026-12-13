"""Formal decoding specification registry (source-grounded; unresolved items stay unresolved).

This module is the single authority on which decoding methods are *established*. A plugin may only
register as ``DOCUMENTED_HISTORICAL`` when its ``method_id`` maps here to a spec whose
``rule_status == "ESTABLISHED"``. A field whose value is ``None`` is UNRESOLVED: no source
inspected so far supports a value, and nothing in the system may guess one.

Inspection record (Stage 3 source investigation, supplied 69-page reference PDF, SHA-256
44f67b07...fdf023). Pages were examined visually (PDF indices 6, 13, 35 = printed pages 43, 50, 72) and
the Kannada text pages 67-69 were examined visually and by OCR. What was and was not found:

FOUND (visible facts only):
  * 27x27 character matrices with a yellow outer band numbered 1..27 along the visible edges.
  * Additional small external labels outside the yellow band (content not legible at inspection
    resolution, therefore NOT transcribed here).
  * Thin coloured diagonal line strokes (red, blue, green, purple, orange) crossing the matrix interior.
  * Filled coloured cells, mostly on or near the boundary, with colours varying between pages.
  * A 3x3 miniature grid captioned "Chapter" at the top-right of each Bandha page, containing coloured cells.
NOT FOUND in the inspected pages:
  * Any textual statement of a traversal rule, direction, ordering, revisit or coverage policy.
  * Any worked example giving a start position together with the resulting ordered cell sequence.
  * Any statement of the meaning of the line/cell colours or of the "Chapter" mini-grid.
  * Any numeric chapter key or submatrix key value.
Consequently NO Bandha traversal rule can currently be derived without guessing, and none is
implemented. The framework (keys, categories, policies, validators, reproduction) is complete so that a
rule can be added the moment a cited source supplies one.
"""

from dataclasses import asdict, dataclass, field, fields

SPEC_VERSION = "spec-1.0.0"

RULE_ESTABLISHED = "ESTABLISHED"
RULE_PARTIAL = "PARTIALLY_ESTABLISHED"
RULE_UNRESOLVED = "UNRESOLVED"

SOURCE_PDF_SHA256 = "44f67b073094d200678dae1df4dd93eadfd7bead0524fb6bca7faddea6fdf023"

_SHARED_OBSERVATIONS: tuple[dict, ...] = (
    {
        "pdf_pages": [6, 13, 35],
        "printed_pages": ["43", "50", "72"],
        "kind": "VISIBLE_FACT",
        "text": "27x27 character matrix with yellow outer band numbered 1..27 on the visible edges.",
    },
    {
        "pdf_pages": [6, 13, 35],
        "kind": "VISIBLE_FACT",
        "text": "Thin coloured diagonal strokes cross the interior; stroke colours and positions differ per page.",
    },
    {
        "pdf_pages": [6, 13, 35],
        "kind": "VISIBLE_FACT",
        "text": "Filled coloured cells appear mostly near the boundary; colour sets differ per page.",
    },
    {
        "pdf_pages": [6, 13, 35],
        "kind": "VISIBLE_FACT",
        "text": 'A 3x3 miniature grid captioned "Chapter" with coloured cells sits at the top-right of each page.',
    },
    {
        "pdf_pages": [6, 13, 35],
        "kind": "VISIBLE_FACT",
        "text": "Small external labels exist outside the yellow band; their content was not legible and is not transcribed.",
    },
    {
        "pdf_pages": [67, 68, 69],
        "kind": "NEGATIVE_FINDING",
        "text": "Kannada verse pages inspected; no explicit traversal rule, key value or worked example was identified.",
    },
)


@dataclass(frozen=True)
class DecodingMethodSpec:
    method_id: str
    name: str
    rule_status: str = RULE_UNRESOLVED
    historical_source: str | None = None
    source_pages: tuple[str, ...] = ()
    start_position_rules: str | None = None
    coordinate_convention: str | None = None
    traversal_definition: str | None = None
    direction: str | None = None
    ordering_rules: str | None = None
    revisit_policy: str | None = None
    coverage_policy: str | None = None
    required_parameters: tuple[str, ...] | None = None
    chapter_key_requirement: str | None = None
    submatrix_key_requirement: str | None = None
    numerical_transformation: str | None = None
    phonetic_transformation: str | None = None
    known_examples: tuple[dict, ...] = ()
    verification_status: str = "UNVERIFIED"
    observations: tuple[dict, ...] = _SHARED_OBSERVATIONS
    unresolved_interpretations: tuple[str, ...] = ()
    missing_information: tuple[str, ...] = field(default_factory=tuple)

    _RULE_FIELDS = (
        "historical_source",
        "start_position_rules",
        "traversal_definition",
        "direction",
        "ordering_rules",
        "revisit_policy",
        "coverage_policy",
        "required_parameters",
        "chapter_key_requirement",
        "submatrix_key_requirement",
        "numerical_transformation",
        "phonetic_transformation",
    )

    def unresolved_fields(self) -> list[str]:
        return [n for n in self._RULE_FIELDS if getattr(self, n) in (None, ())]

    def has_known_examples(self) -> bool:
        return len(self.known_examples) > 0

    def to_dict(self) -> dict:
        d = asdict(self)
        d["unresolved_fields"] = self.unresolved_fields()
        d["implementable"] = self.is_implementable()
        d["spec_version"] = SPEC_VERSION
        d["source_pdf_sha256"] = SOURCE_PDF_SHA256
        return d

    def is_implementable(self) -> bool:
        """A method may be implemented as DOCUMENTED_HISTORICAL only if its rule is established, every
        rule field is resolved, and at least one independent known example exists to test against."""
        return (
            self.rule_status == RULE_ESTABLISHED
            and not self.unresolved_fields()
            and self.has_known_examples()
        )


_COMMON_QUESTIONS = (
    "Meaning (if any) of diagonal-stroke colours.",
    "Meaning (if any) of coloured filled cells and whether they mark starts, ends, keys or something else.",
    "Role of the 3x3 'Chapter' miniature grid (selector of a 9x9 submatrix, chapter indicator, or other).",
    "Meaning of the external labels outside the yellow band.",
    "Whether traversal is cell-by-cell, along drawn lines, or defined over submatrices.",
    "Whether the same rule applies to every chapter / Cakra.",
)

# Families named in the Stage 3 brief. Their EXISTENCE as target topics is from the brief; their rules are
# not established by any source inspected, so every rule field is None.
DECODING_SPECIFICATION: tuple[DecodingMethodSpec, ...] = (
    DecodingMethodSpec(
        method_id="CAKRA_BANDHA",
        name="Cakra-Bandha",
        coordinate_convention=(
            "Implementation convention: 1-based (row, column), rows top to bottom and columns left to right on the "
            "orientation-corrected page; consistent with the yellow 1..27 band numbering. Axis orientation against "
            "each diagram is not yet specialist-verified."
        ),
        unresolved_interpretations=_COMMON_QUESTIONS,
        missing_information=(
            "A cited statement of how the Cakra is traversed.",
            "At least one worked example (start cell -> ordered cells -> extracted values).",
            "Whether a chapter key is required and its value domain.",
        ),
    ),
    DecodingMethodSpec(
        method_id="NAVAMANKA_BANDHA",
        name="Navamanka-Bandha",
        coordinate_convention="Same implementation convention as CAKRA_BANDHA (unverified).",
        unresolved_interpretations=_COMMON_QUESTIONS
        + (
            "Documented relationship between the 27x27 Cakra and nine 9x9 Navamanka arrangements "
            "(only the geometric 3x3 partition is computable; its historical meaning is unresolved).",
        ),
        missing_information=(
            "A cited statement defining the Navamanka arrangement and how a submatrix is selected.",
            "Submatrix key definition and value domain.",
            "At least one worked example.",
        ),
    ),
    DecodingMethodSpec(
        method_id="SHRENI_BANDHA",
        name="Shreni-Bandha",
        coordinate_convention="Same implementation convention as CAKRA_BANDHA (unverified).",
        unresolved_interpretations=_COMMON_QUESTIONS,
        missing_information=(
            "A cited statement of what a 'Shreni' arrangement is in the supplied diagrams.",
            "At least one worked example.",
        ),
    ),
)

_BY_ID = {s.method_id: s for s in DECODING_SPECIFICATION}


def list_specifications() -> list[dict]:
    return [s.to_dict() for s in DECODING_SPECIFICATION]


def get_specification(method_id: str) -> DecodingMethodSpec | None:
    return _BY_ID.get(method_id)


def is_method_established(method_id: str | None) -> bool:
    spec = _BY_ID.get(method_id or "")
    return bool(spec and spec.is_implementable())


def specification_integrity_errors() -> list[str]:
    """Self-check used by tests: no spec may claim ESTABLISHED while fields are unresolved."""
    errs: list[str] = []
    for s in DECODING_SPECIFICATION:
        if s.rule_status == RULE_ESTABLISHED and (s.unresolved_fields() or not s.has_known_examples()):
            errs.append(f"{s.method_id} claims ESTABLISHED with unresolved fields or no known example.")
        if s.rule_status != RULE_ESTABLISHED and not s.missing_information:
            errs.append(f"{s.method_id} is not established but lists no missing information.")
    valid_fields = {f.name for f in fields(DecodingMethodSpec)}
    for n in DecodingMethodSpec._RULE_FIELDS:
        if n not in valid_fields:
            errs.append(f"Unknown rule field {n}.")
    return errs
