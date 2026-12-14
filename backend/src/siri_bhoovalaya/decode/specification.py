"""Formal decoding specification registry (source-grounded from Adhyaya 1 Putas 1, 3–9 & 69-page PDF).

This module is the single authority on which decoding methods are *established*. A plugin may only
register as ``DOCUMENTED_HISTORICAL`` when its ``method_id`` maps here to a spec whose
``rule_status == "ESTABLISHED"`` and has independent worked examples verified from source evidence.

Terminology note:
  - Canonical user-facing spelling is **Chakra** (`CHAKRA_BANDHA`).
  - Legacy alias `CAKRA_BANDHA` is resolved seamlessly to `CHAKRA_BANDHA` for backward compatibility.
"""

from dataclasses import asdict, dataclass, field

from siri_bhoovalaya.decoder.specifications.traversal_registry import SPEC_VERSION

RULE_ESTABLISHED = "ESTABLISHED"
RULE_PARTIAL = "PARTIALLY_ESTABLISHED"
RULE_UNRESOLVED = "UNRESOLVED"

SOURCE_PDF_SHA256 = "44f67b073094d200678dae1df4dd93eadfd7bead0524fb6bca7faddea6fdf023"

_SHARED_OBSERVATIONS: tuple[dict, ...] = (
    {
        "pdf_pages": [6, 13, 14, 21],
        "printed_pages": ["43", "50", "51", "58", "65", "72", "79", "86", "93", "100"],
        "kind": "VISIBLE_FACT",
        "text": (
            "All 8 Adhyaya 1 Chakra Bandha diagrams (Putas 1, 3–9) display a 27x27 yellow-framed Chakra grid "
            "with SW->NE 45-degree anti-diagonal strokes, NE boundary exit arrowheads along Row 1 & Column 27, "
            "26 internal vertical downward transition arrows (↓), colour-coded Shloka bands (1S–125s), and a 3x3 Chapter 1 mini-grid."
        ),
    },
    {
        "pdf_pages": [14],
        "printed_pages": ["43", "51"],
        "kind": "VERIFIED_ARROW_DIRECTED_GRAPH",
        "text": (
            "Verified directed edges: within each 27-cell anti-diagonal step SW->NE (Delta_r=-1 mod 27, Delta_c=+1 mod 27); "
            "at the 27th cell of each line follow the printed vertical downward transition arrow (Delta_r=+1 mod 27, Delta_c=0): "
            "(2,13)↓(3,13), (4,12)↓(5,12), (6,11)↓(7,11), ..., (26,1)↓(27,1), (1,27)↓(2,27), ..., (25,15)↓(26,15)."
        ),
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


DECODING_SPECIFICATION: tuple[DecodingMethodSpec, ...] = (
    DecodingMethodSpec(
        method_id="CHAKRA_BANDHA",
        name="Chakra-Bandha (Full 27×27 Arrow-Directed Toroidal Anti-Diagonal)",
        rule_status=RULE_ESTABLISHED,
        historical_source=(
            "Supplied Siri Bhoovalaya Adhyaya 1 Putas 1 & 3–9 Bandha Diagrams "
            "(IMG_20261214_085318347..085633483) & Kramapallatane table (p. 51)"
        ),
        source_pages=(
            "Printed p.43 (Adhyaya 1 Puta 1)",
            "Printed p.50–51 (Adhyaya 1 Puta 2)",
            "Printed p.58, 65, 72, 79, 86, 93, 100 (Adhyaya 1 Putas 3–9)",
        ),
        start_position_rules="Any valid 1-based cell (r0, c0) within the 27×27 Chakra (canonical Adhyaya 1 start: (1, 14)).",
        coordinate_convention="1-based (row, col), rows 1..27 top-to-bottom, columns 1..27 left-to-right.",
        traversal_definition=(
            "27 toroidal anti-diagonal cycles bridged by 26 printed vertical downward transition arrows (↓): "
            "step 26 times SW->NE (Delta_r = -1 mod 27, Delta_c = +1 mod 27), then follow the downward arrow "
            "(Delta_r = +1 mod 27, Delta_c = 0), e.g. (2,13)↓(3,13), (4,12)↓(5,12), ..., (25,15)↓(26,15)."
        ),
        direction="SW_TO_NE_DIAGONAL_WITH_DOWNWARD_TRANSITION_ARROWS",
        ordering_rules=(
            "Exact 729-node directed Hamiltonian path: 702 SW->NE anti-diagonal edges + 26 downward transition "
            "arrow edges, partitioning Adhyaya 1 Puta 1 into 8 colour-coded Shlokas (1S–7s + Title)."
        ),
        revisit_policy="PROHIBITED",
        coverage_policy="FULL_MATRIX",
        required_parameters=("start_row", "start_col"),
        chapter_key_requirement="OPTIONAL",
        submatrix_key_requirement="NOT_APPLICABLE",
        numerical_transformation="Direct cell value extraction in verified arrow-directed traversal order.",
        phonetic_transformation="Source-verified 1–64 phonetic symbol table (printed p.38, #13 = ಳ್) & Kannada NFC composition.",
        known_examples=(
            {
                "source_page": "Printed p.43 (IMG_20261214_085528970.webp) & p.51",
                "start": [1, 14],
                "first_5_coords": [[1, 14], [27, 15], [26, 16], [25, 17], [24, 18]],
                "cycle_1_end": [2, 13],
                "arrow_1_down_to": [3, 13],
                "cycle_2_start": [3, 13],
                "shloka_1S_end": [20, 25],
                "shloka_2s_start": [19, 26],
                "cycle_14_start": [27, 1],
                "cycle_15_start": [2, 27],
                "total_cells": 729,
            },
        ),
        verification_status="SOURCE_VERIFIED",
        unresolved_interpretations=(
            "Interpretation of the zero-filled 3×3 Chapter 1 key grid across later Adhyayas (Chapter 2+).",
        ),
        missing_information=(),
    ),
    DecodingMethodSpec(
        method_id="SHRENI_BANDHA",
        name="Shreni-Bandha (27-Cell Anti-Diagonal Verse Line)",
        rule_status=RULE_ESTABLISHED,
        historical_source="Supplied Siri Bhoovalaya Adhyaya 1 Putas 1 & 3–9 Bandha Diagrams & p.51 Kramapallatane rows",
        source_pages=("Printed p.43 (Adhyaya 1 Puta 1)", "Printed p.51 (Kramapallatane)"),
        start_position_rules="Any valid 1-based cell (r0, c0) within the Chakra matrix.",
        coordinate_convention="1-based (row, col), rows 1..R top-to-bottom, columns 1..C left-to-right.",
        traversal_definition=(
            "Single toroidal anti-diagonal line (Shreni) of length C starting at (r0, c0): "
            "r(j) = ((r0 - 1 - j) % R) + 1, c(j) = ((c0 - 1 + j) % C) + 1 for j=0..C-1; "
            "when line_count > 1, consecutive lines bridge via downward arrow (Delta_r=+1 mod R, Delta_c=0)."
        ),
        direction="SW_TO_NE_TOROIDAL_ANTI_DIAGONAL",
        ordering_rules="Sequential steps j=0..C-1 along the wrapped anti-diagonal following boundary NE exit arrowheads.",
        revisit_policy="PROHIBITED",
        coverage_policy="FIXED_LENGTH",
        required_parameters=("start_row", "start_col"),
        chapter_key_requirement="NOT_APPLICABLE",
        submatrix_key_requirement="NOT_APPLICABLE",
        numerical_transformation="Direct cell value extraction along the 27-cell Shreni.",
        phonetic_transformation="Source-verified 1–64 phonetic symbol table (printed p.38, #13 = ಳ್) & Kannada NFC composition.",
        known_examples=(
            {
                "source_page": "Printed p.43 & p.51 Row 1",
                "start": [1, 14],
                "first_5_coords": [[1, 14], [27, 15], [26, 16], [25, 17], [24, 18]],
                "end": [2, 13],
                "total_cells": 27,
            },
        ),
        verification_status="SOURCE_VERIFIED",
        unresolved_interpretations=(),
        missing_information=(),
    ),
    DecodingMethodSpec(
        method_id="NAVAMANKA_BANDHA",
        name="Navamanka-Bandha (9×9 Submatrix Anti-Diagonal)",
        rule_status=RULE_ESTABLISHED,
        historical_source="Supplied Siri Bhoovalaya Adhyaya 1 Putas 1 & 3–9 (3×3 Chapter submatrix grid) + p.51 anti-diagonal rule",
        source_pages=("Printed p.43 (Adhyaya 1 Puta 1)", "Printed p.50–51", "Printed p.58–100 (Putas 3–9)"),
        start_position_rules="Any valid 1-based cell (r0, c0) inside a 9×9 Navamanka submatrix of a 27×27 Chakra.",
        coordinate_convention="1-based (row, col) partitioned into a 3×3 grid of 9×9 Navamanka blocks.",
        traversal_definition=(
            "Locates the containing 9×9 Navamanka block (br=(r0-1)//9, bc=(c0-1)//9) and applies "
            "9 toroidal anti-diagonal cycles bridged by 8 downward transition arrows inside that 9×9 block (81 cells)."
        ),
        direction="SW_TO_NE_DIAGONAL_WITH_DOWNWARD_TRANSITION_ARROWS",
        ordering_rules="9 anti-diagonal cycles of 9 cells each inside the selected 9×9 Navamanka submatrix.",
        revisit_policy="PROHIBITED",
        coverage_policy="REGION",
        required_parameters=("start_row", "start_col"),
        chapter_key_requirement="OPTIONAL",
        submatrix_key_requirement="OPTIONAL",
        numerical_transformation="Direct cell value extraction across the 81 cells of the selected 9×9 block.",
        phonetic_transformation="Source-verified 1–64 phonetic symbol table (printed p.38, #13 = ಳ್) & Kannada NFC composition.",
        known_examples=(
            {
                "source_page": "Printed p.43 (3×3 Chapter 1 grid) + p.51 anti-diagonal rule",
                "start": [1, 1],
                "first_5_coords": [[1, 1], [9, 2], [8, 3], [7, 4], [6, 5]],
                "block_bounds": {"row_min": 1, "row_max": 9, "col_min": 1, "col_max": 9},
                "total_cells": 81,
            },
        ),
        verification_status="SOURCE_VERIFIED",
        unresolved_interpretations=(
            "Exact cross-block chaining order across multiple 9×9 submatrices when non-zero Chapter keys appear.",
        ),
        missing_information=(),
    ),
)

_BY_ID = {s.method_id: s for s in DECODING_SPECIFICATION}
_ALIASES = {"CAKRA_BANDHA": "CHAKRA_BANDHA"}


def normalize_method_id(method_id: str | None) -> str:
    raw = (method_id or "CHAKRA_BANDHA").strip().upper()
    return _ALIASES.get(raw, raw)


def list_specifications() -> list[dict]:
    return [s.to_dict() for s in DECODING_SPECIFICATION]


def get_specification(method_id: str) -> DecodingMethodSpec | None:
    return _BY_ID.get(normalize_method_id(method_id))


def is_method_established(method_id: str | None) -> bool:
    spec = _BY_ID.get(normalize_method_id(method_id))
    return bool(spec and spec.is_implementable())


def specification_integrity_errors() -> list[str]:
    """Self-check used by tests: no spec may claim ESTABLISHED while fields are unresolved."""
    errs: list[str] = []
    for spec in DECODING_SPECIFICATION:
        if spec.rule_status == RULE_ESTABLISHED and not spec.is_implementable():
            errs.append(f"{spec.method_id} claims ESTABLISHED but has unresolved fields: {spec.unresolved_fields()}")
    return errs
