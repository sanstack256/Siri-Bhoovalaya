"""Source-verified Shreni-Bandha traversal implementation (single or multi-line 27-cell anti-diagonal).

Follows the exact SW->NE anti-diagonal Shreni progression documented on Adhyaya 1 Putas 1 & 3–9
and printed p. 51 (Kramapallatane table). When `line_count > 1`, consecutive Shreni lines are
bridged by the exact printed vertical downward transition arrow (↓, Delta_r = +1 mod R, Delta_c = 0).
"""

from __future__ import annotations

from typing import Any

from siri_bhoovalaya.decode.bandhas.base import (
    CATEGORY_DOCUMENTED_HISTORICAL,
    BandhaPlugin,
)
from siri_bhoovalaya.decoder.bandhas.chakra_bandha import CHAKRA_DIRECTIONS
from siri_bhoovalaya.decoder.specifications.traversal_registry import SPEC_VERSION


class ShreniBandha(BandhaPlugin):
    """27-cell toroidal anti-diagonal Shreni line (with downward transition arrows for multi-line reads)."""

    name = "shreni_bandha"
    version = "2.0.0"
    spec_version = SPEC_VERSION
    source_reference = "Siri Bhoovalaya Adhyaya 1 Putas 1 & 3–9 Bandha Diagrams (p. 43) & Kramapallatane Row 1..27 (p. 51)"
    category = CATEGORY_DOCUMENTED_HISTORICAL
    is_synthetic_test_only = False
    method_id = "SHRENI_BANDHA"
    revisit_policy = "PROHIBITED"
    coverage_policy = "FIXED_LENGTH"
    supported_dimensions = {"min_rows": 3, "min_cols": 3}
    chapter_key_requirement = "NOT_APPLICABLE"
    submatrix_key_requirement = "NOT_APPLICABLE"

    def parameter_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "direction": {
                    "type": "string",
                    "enum": ["NORTH_EAST", "SOUTH_WEST", "SOUTH_EAST", "NORTH_WEST"],
                    "default": "NORTH_EAST",
                },
                "line_count": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 27,
                    "default": 1,
                    "description": "Number of consecutive 27-cell Shreni lines bridged by vertical transition arrows (default 1).",
                },
            },
            "additionalProperties": False,
        }

    def generate_directed_steps(
        self,
        *,
        rows: int,
        cols: int,
        start: tuple[int, int],
        params: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        r0, c0 = start
        p = params or {}
        direction = str(p.get("direction", "NORTH_EAST")).upper()
        step_dr, step_dc, arr_dr, arr_dc, arr_name = CHAKRA_DIRECTIONS.get(
            direction, CHAKRA_DIRECTIONS["NORTH_EAST"]
        )
        lines = max(1, min(int(p.get("line_count", 1)), rows))

        r, c = r0, c0
        steps: list[dict[str, Any]] = [
            {
                "row": r,
                "col": c,
                "edge_type_from_prev": "START",
                "is_arrow_transition": False,
                "is_toroidal_wrap": False,
                "arrow_mark": None,
                "shreni_line": 1,
            }
        ]
        for cyc in range(lines):
            for _ in range(cols - 1):
                nr = ((r - 1 + step_dr) % rows) + 1
                nc = ((c - 1 + step_dc) % cols) + 1
                is_wrap = abs(nr - r) > 1 or abs(nc - c) > 1
                steps.append(
                    {
                        "row": nr,
                        "col": nc,
                        "edge_type_from_prev": f"TOROIDAL_WRAP_{direction}" if is_wrap else f"DIAGONAL_{direction}",
                        "is_arrow_transition": False,
                        "is_toroidal_wrap": is_wrap,
                        "arrow_mark": f"BOUNDARY_{direction}_EXIT" if is_wrap else None,
                        "shreni_line": cyc + 1,
                    }
                )
                r, c = nr, nc
            if cyc < lines - 1:
                nr = ((r - 1 + arr_dr) % rows) + 1
                nc = ((c - 1 + arr_dc) % cols) + 1
                is_wrap = abs(nr - r) > 1 or abs(nc - c) > 1
                steps.append(
                    {
                        "row": nr,
                        "col": nc,
                        "edge_type_from_prev": "INTERNAL_DOWN_ARROW" if arr_name == "S" else "INTERNAL_UP_ARROW",
                        "is_arrow_transition": True,
                        "is_toroidal_wrap": is_wrap,
                        "arrow_mark": "PRINTED_VERTICAL_DOWN_ARROW" if arr_name == "S" else "REVERSE_VERTICAL_UP_ARROW",
                        "shreni_line": cyc + 2,
                    }
                )
                r, c = nr, nc
        return steps

    def generate_path(
        self,
        *,
        rows: int,
        cols: int,
        start: tuple[int, int],
        params: dict[str, Any] | None = None,
    ) -> list[tuple[int, int]]:
        return [(s["row"], s["col"]) for s in self.generate_directed_steps(rows=rows, cols=cols, start=start, params=params)]

    def explain_traversal(self, coords: list[tuple[int, int]], *, params: dict[str, Any] | None = None) -> str:
        if not coords:
            return "Empty Shreni-Bandha traversal."
        direction = str((params or {}).get("direction", "NORTH_EAST")).upper()
        return (
            f"Shreni-Bandha toroidal anti-diagonal line ({direction}) starting at ({coords[0][0]}, {coords[0][1]}) "
            f"across {len(coords)} cells and ending at ({coords[-1][0]}, {coords[-1][1]})."
        )
