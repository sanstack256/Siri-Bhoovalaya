"""Source-grounded Navamanka-Bandha (9×9 submatrix block) traversal implementation.

Grounded in the 3×3 'Chapter 1' submatrix key grid printed alongside every Adhyaya 1 Chakra
diagram (Putas 1 & 3–9, pp. 43, 58, 65, 72, 79, 86, 93, 100) combined with the SW->NE anti-diagonal
+ downward transition arrow (↓) law within the selected 9×9 Navamanka block (81 cells).

Epistemic note: Cross-block chaining order across multiple 9×9 submatrices remains explicitly
recorded as UNRESOLVED until Chapter 2+ non-zero Chapter-grid reference tables are verified.
"""

from __future__ import annotations

from typing import Any

from siri_bhoovalaya.decode.bandhas.base import (
    CATEGORY_DOCUMENTED_HISTORICAL,
    BandhaPlugin,
)
from siri_bhoovalaya.decoder.bandhas.chakra_bandha import CHAKRA_DIRECTIONS
from siri_bhoovalaya.decoder.specifications.traversal_registry import SPEC_VERSION


class NavamankaBandha(BandhaPlugin):
    """9×9 Navamanka submatrix arrow-directed toroidal anti-diagonal sweep (81 cells)."""

    name = "navamanka_bandha"
    version = "2.0.0"
    spec_version = SPEC_VERSION
    source_reference = "Siri Bhoovalaya Adhyaya 1 Putas 1 & 3–9 (3×3 Chapter 1 submatrix grid) + p. 51 anti-diagonal rule"
    category = CATEGORY_DOCUMENTED_HISTORICAL
    is_synthetic_test_only = False
    method_id = "NAVAMANKA_BANDHA"
    revisit_policy = "PROHIBITED"
    coverage_policy = "REGION"
    supported_dimensions = {"rows_divisible_by": 9, "cols_divisible_by": 9}
    chapter_key_requirement = "OPTIONAL"
    submatrix_key_requirement = "OPTIONAL"

    def parameter_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "direction": {
                    "type": "string",
                    "enum": ["NORTH_EAST", "SOUTH_WEST", "SOUTH_EAST", "NORTH_WEST"],
                    "default": "NORTH_EAST",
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
        block_r = (r0 - 1) // 9
        block_c = (c0 - 1) // 9
        lr = (r0 - 1) % 9
        lc = (c0 - 1) % 9

        steps: list[dict[str, Any]] = [
            {
                "row": block_r * 9 + lr + 1,
                "col": block_c * 9 + lc + 1,
                "edge_type_from_prev": "START",
                "is_arrow_transition": False,
                "is_toroidal_wrap": False,
                "arrow_mark": None,
                "shreni_line": 1,
            }
        ]
        for cyc in range(9):
            for _ in range(8):
                nlr = (lr + step_dr) % 9
                nlc = (lc + step_dc) % 9
                is_wrap = abs(nlr - lr) > 1 or abs(nlc - lc) > 1
                steps.append(
                    {
                        "row": block_r * 9 + nlr + 1,
                        "col": block_c * 9 + nlc + 1,
                        "edge_type_from_prev": f"TOROIDAL_WRAP_{direction}" if is_wrap else f"DIAGONAL_{direction}",
                        "is_arrow_transition": False,
                        "is_toroidal_wrap": is_wrap,
                        "arrow_mark": f"BLOCK_BOUNDARY_{direction}" if is_wrap else None,
                        "shreni_line": cyc + 1,
                    }
                )
                lr, lc = nlr, nlc
            if cyc < 8:
                nlr = (lr + arr_dr) % 9
                nlc = (lc + arr_dc) % 9
                is_wrap = abs(nlr - lr) > 1 or abs(nlc - lc) > 1
                steps.append(
                    {
                        "row": block_r * 9 + nlr + 1,
                        "col": block_c * 9 + nlc + 1,
                        "edge_type_from_prev": "INTERNAL_DOWN_ARROW" if arr_name == "S" else "INTERNAL_UP_ARROW",
                        "is_arrow_transition": True,
                        "is_toroidal_wrap": is_wrap,
                        "arrow_mark": "SUBMATRIX_VERTICAL_DOWN_ARROW" if arr_name == "S" else "SUBMATRIX_VERTICAL_UP_ARROW",
                        "shreni_line": cyc + 2,
                    }
                )
                lr, lc = nlr, nlc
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
            return "Empty Navamanka-Bandha traversal."
        br = (coords[0][0] - 1) // 9 + 1
        bc = (coords[0][1] - 1) // 9 + 1
        direction = str((params or {}).get("direction", "NORTH_EAST")).upper()
        return (
            f"Navamanka-Bandha 9×9 submatrix ({br},{bc}) arrow-directed sweep ({direction}) starting at "
            f"({coords[0][0]}, {coords[0][1]}) across {len(coords)} cells and ending at ({coords[-1][0]}, {coords[-1][1]})."
        )
