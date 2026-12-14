"""Source-verified 27×27 Chakra-Bandha traversal implementation.

Grounded in Adhyaya 1 Putas 1, 3–9 Bandha diagrams (printed pp. 43, 58, 65, 72, 79, 86, 93, 100)
and the p. 51 Kramapallatane coordinate table:
  - Within each 27-cell anti-diagonal Shreni: step SW->NE (Delta_r = -1 mod R, Delta_c = +1 mod C)
    matching the boundary NE exit arrowheads printed along Row 1 and Column 27.
  - At the end of each 27-cell Shreni (step 27, 54, ..., 702): take the printed vertical downward
    transition arrow (Delta_r = +1 mod R, Delta_c = 0), e.g. (2,13) ↓ (3,13), (4,12) ↓ (5,12),
    ..., (25,15) ↓ (26,15).
  - Exact Hamiltonian bijection over all 729 cells with zero revisits.
"""

from __future__ import annotations

from typing import Any

from siri_bhoovalaya.decode.bandhas.base import (
    CATEGORY_DOCUMENTED_HISTORICAL,
    BandhaPlugin,
)
from siri_bhoovalaya.decoder.specifications.traversal_registry import (
    SPEC_VERSION,
    get_directional_edges,
)

# Direction vectors: (step_dr, step_dc, transition_arrow_dr, transition_arrow_dc, arrow_dir_name)
CHAKRA_DIRECTIONS: dict[str, tuple[int, int, int, int, str]] = {
    "NORTH_EAST": (-1, 1, 1, 0, "S"),   # Source-verified: SW->NE diagonal + DOWN arrow (↓)
    "SOUTH_WEST": (1, -1, -1, 0, "N"),  # Exact reverse: NE->SW diagonal + UP arrow (↑)
    "SOUTH_EAST": (1, 1, -1, 0, "N"),   # Main-diagonal NW->SE + UP arrow (↑)
    "NORTH_WEST": (-1, -1, 1, 0, "S"),  # Main-diagonal SE->NW + DOWN arrow (↓)
}


class ChakraBandha(BandhaPlugin):
    """Full 27×27 Chakra-Bandha arrow-directed toroidal anti-diagonal sweep (729 cells)."""

    name = "chakra_bandha"
    version = "2.0.0"
    spec_version = SPEC_VERSION
    source_reference = (
        "Siri Bhoovalaya Adhyaya 1 Putas 1 & 3–9 Bandha Diagrams (printed pp. 43, 58, 65, 72, 79, 86, 93, 100) "
        "& Kramapallatane table (p. 51)"
    )
    category = CATEGORY_DOCUMENTED_HISTORICAL
    is_synthetic_test_only = False
    method_id = "CHAKRA_BANDHA"
    legacy_method_ids = ("CAKRA_BANDHA",)
    revisit_policy = "PROHIBITED"
    coverage_policy = "FULL_MATRIX"
    supported_dimensions = {"exact_rows": 27, "exact_cols": 27}
    chapter_key_requirement = "OPTIONAL"
    submatrix_key_requirement = "NOT_APPLICABLE"

    def parameter_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "direction": {
                    "type": "string",
                    "enum": ["NORTH_EAST", "SOUTH_WEST", "SOUTH_EAST", "NORTH_WEST"],
                    "default": "NORTH_EAST",
                    "description": (
                        "Diagonal progression direction. NORTH_EAST (SW->NE with 26 downward vertical "
                        "transition arrows ↓) is the primary source-verified Chakra-Bandha rule."
                    ),
                },
                "max_cycles": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 27,
                    "default": 27,
                    "description": "Number of 27-cell anti-diagonal cycles to traverse (default 27 = all 729 cells).",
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
        """Generate ordered steps annotated with exact arrow-transition and toroidal-wrap metadata."""
        r0, c0 = start
        p = params or {}
        direction = str(p.get("direction", "NORTH_EAST")).upper()
        step_dr, step_dc, arr_dr, arr_dc, arr_name = CHAKRA_DIRECTIONS.get(
            direction, CHAKRA_DIRECTIONS["NORTH_EAST"]
        )
        max_cycles = max(1, min(int(p.get("max_cycles", rows)), rows))

        # Use verified static graph directly when canonical 27x27 NORTH_EAST from (1,14)
        if rows == 27 and cols == 27 and start == (1, 14) and direction == "NORTH_EAST" and max_cycles == 27:
            graph = get_directional_edges()["graphs"]["CHAKRA_BANDHA"]
            edges = graph["edges"]
            steps: list[dict[str, Any]] = [
                {
                    "row": 1,
                    "col": 14,
                    "edge_type_from_prev": "START",
                    "is_arrow_transition": False,
                    "is_toroidal_wrap": False,
                    "arrow_mark": "SHLOKA_1S_START",
                    "shreni_line": 1,
                }
            ]
            for edge in edges:
                to_pt = edge["to"]
                steps.append(
                    {
                        "row": int(to_pt["row"]),
                        "col": int(to_pt["column"]),
                        "edge_type_from_prev": edge["edge_type"],
                        "is_arrow_transition": edge["edge_type"] == "INTERNAL_DOWN_ARROW",
                        "is_toroidal_wrap": bool(edge["is_toroidal_wrap"]),
                        "arrow_mark": edge.get("arrow_mark"),
                        "shreni_line": int(edge["shreni_line"]) + (1 if edge["edge_type"] == "INTERNAL_DOWN_ARROW" else 0),
                    }
                )
            return steps

        # General arrow-directed Chakra-Bandha from any valid (r0, c0) and direction
        r, c = r0, c0
        steps = [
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
        for cyc in range(max_cycles):
            for j in range(cols - 1):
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
            if cyc < max_cycles - 1:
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
            return "Empty Chakra-Bandha traversal."
        direction = str((params or {}).get("direction", "NORTH_EAST")).upper()
        arrow_note = "26 downward vertical transition arrows (↓, Δr=+1, Δc=0)" if direction in ("NORTH_EAST", "NORTH_WEST") else "26 upward vertical transition arrows (↑, Δr=-1, Δc=0)"
        return (
            f"Chakra-Bandha arrow-directed toroidal sweep ({direction}) starting at ({coords[0][0]}, {coords[0][1]}), "
            f"following diagonal steps bridged by {arrow_note} across {len(coords)} cells and ending at ({coords[-1][0]}, {coords[-1][1]})."
        )
