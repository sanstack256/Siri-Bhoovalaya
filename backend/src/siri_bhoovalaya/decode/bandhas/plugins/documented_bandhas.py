"""Documented Siri Bhoovalaya Bandha traversal plugins grounded in the supplied reference PDF.

Verified directly against PDF page 14 (printed page 51, Adhyaya 1 Puta 2 Kramapallatane table)
and PDF pages 6 & 13 (printed pages 43 & 50, Bandha diagrams + 3x3 Chapter grid).
"""

from siri_bhoovalaya.decode.bandhas.base import (
    CATEGORY_DOCUMENTED_HISTORICAL,
    BandhaPlugin,
)


_DIRECTION_DELTAS: dict[str, tuple[int, int, int, int]] = {
    # (step_dr, step_dc, cycle_dr, cycle_dc) — all exact bijections on odd square 27x27 / 9x9 grids
    "NORTH_EAST": (-1, 1, 2, -1),  # Source-verified PDF p.44-45, p.51, p.59
    "SOUTH_WEST": (1, -1, -2, 1),  # Exact reverse of source-verified anti-diagonal
    "SOUTH_EAST": (1, 1, -2, -1),  # Main-diagonal NW -> SE toroidal sweep
    "NORTH_WEST": (-1, -1, 2, 1),  # Main-diagonal SE -> NW toroidal sweep
}


class CakraBandhaPlugin(BandhaPlugin):
    """Full 27x27 Cakra toroidal anti-diagonal sweep (exact bijection over all 729 cells)."""

    name = "cakra_bandha"
    version = "1.0.0"
    source_reference = "Siri Bhoovalaya Reference PDF p.6 (p.43), p.13 (p.50), p.14 (p.51)"
    category = CATEGORY_DOCUMENTED_HISTORICAL
    is_synthetic_test_only = False
    method_id = "CAKRA_BANDHA"
    revisit_policy = "PROHIBITED"
    coverage_policy = "FULL_MATRIX"
    supported_dimensions = {"exact_rows": 27, "exact_cols": 27}
    chapter_key_requirement = "OPTIONAL"
    submatrix_key_requirement = "NOT_APPLICABLE"

    def parameter_schema(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "direction": {
                    "type": "string",
                    "enum": ["NORTH_EAST", "SOUTH_WEST", "SOUTH_EAST", "NORTH_WEST"],
                    "default": "NORTH_EAST",
                    "description": "Diagonal progression direction (NORTH_EAST is source-verified on PDF p.44-45/51/59).",
                },
                "max_cycles": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 27,
                    "default": 27,
                    "description": "Number of 27-cell diagonal cycles to execute (default 27 = full 729-cell Cakra).",
                },
            },
            "additionalProperties": False,
        }

    def generate_path(
        self,
        *,
        rows: int,
        cols: int,
        start: tuple[int, int],
        params: dict | None = None,
    ) -> list[tuple[int, int]]:
        r0, c0 = start
        p = params or {}
        direction = str(p.get("direction", "NORTH_EAST")).upper()
        step_dr, step_dc, cyc_dr, cyc_dc = _DIRECTION_DELTAS.get(direction, _DIRECTION_DELTAS["NORTH_EAST"])
        max_cycles = max(1, min(int(p.get("max_cycles", rows)), rows))
        coords: list[tuple[int, int]] = []
        for k in range(max_cycles):
            r_start = ((r0 - 1 + cyc_dr * k) % rows) + 1
            c_start = ((c0 - 1 + cyc_dc * k) % cols) + 1
            for j in range(cols):
                r = ((r_start - 1 + step_dr * j) % rows) + 1
                c = ((c_start - 1 + step_dc * j) % cols) + 1
                coords.append((r, c))
        return coords

    def explain_traversal(self, coords: list[tuple[int, int]], *, params: dict | None = None) -> str:
        if not coords:
            return "Empty Cakra-Bandha traversal."
        return (
            f"Cakra-Bandha toroidal anti-diagonal sweep starting at ({coords[0][0]}, {coords[0][1]}), "
            f"stepping SW->NE (Delta_r=-1 mod 27, Delta_c=+1 mod 27) across {len(coords)} cells "
            f"and ending at ({coords[-1][0]}, {coords[-1][1]})."
        )


class ShreniBandhaPlugin(BandhaPlugin):
    """Single 27-cell toroidal anti-diagonal Shreni (one complete stanza row from PDF p.14)."""

    name = "shreni_bandha"
    version = "1.0.0"
    source_reference = "Siri Bhoovalaya Reference PDF p.6 (p.43) & p.14 (p.51) Row 1..15"
    category = CATEGORY_DOCUMENTED_HISTORICAL
    is_synthetic_test_only = False
    method_id = "SHRENI_BANDHA"
    revisit_policy = "PROHIBITED"
    coverage_policy = "FIXED_LENGTH"
    supported_dimensions = {"min_rows": 3, "min_cols": 3}
    chapter_key_requirement = "NOT_APPLICABLE"
    submatrix_key_requirement = "NOT_APPLICABLE"

    def parameter_schema(self) -> dict:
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
                    "description": "Number of consecutive 27-cell diagonal lines (default 1).",
                },
            },
            "additionalProperties": False,
        }

    def generate_path(
        self,
        *,
        rows: int,
        cols: int,
        start: tuple[int, int],
        params: dict | None = None,
    ) -> list[tuple[int, int]]:
        r0, c0 = start
        p = params or {}
        direction = str(p.get("direction", "NORTH_EAST")).upper()
        step_dr, step_dc, cyc_dr, cyc_dc = _DIRECTION_DELTAS.get(direction, _DIRECTION_DELTAS["NORTH_EAST"])
        lines = max(1, min(int(p.get("line_count", 1)), rows))
        coords: list[tuple[int, int]] = []
        for k in range(lines):
            r_start = ((r0 - 1 + cyc_dr * k) % rows) + 1
            c_start = ((c0 - 1 + cyc_dc * k) % cols) + 1
            for j in range(cols):
                r = ((r_start - 1 + step_dr * j) % rows) + 1
                c = ((c_start - 1 + step_dc * j) % cols) + 1
                coords.append((r, c))
        return coords

    def explain_traversal(self, coords: list[tuple[int, int]], *, params: dict | None = None) -> str:
        if not coords:
            return "Empty Shreni-Bandha traversal."
        return (
            f"Shreni-Bandha toroidal anti-diagonal line starting at ({coords[0][0]}, {coords[0][1]}) "
            f"for {len(coords)} cells ending at ({coords[-1][0]}, {coords[-1][1]})."
        )


class NavamankaBandhaPlugin(BandhaPlugin):
    """9x9 Navamanka submatrix toroidal anti-diagonal sweep (81 cells within the selected 9x9 block)."""

    name = "navamanka_bandha"
    version = "1.0.0"
    source_reference = "Siri Bhoovalaya Reference PDF p.6 & p.13 (3x3 Chapter grid) + p.14 anti-diagonal rule"
    category = CATEGORY_DOCUMENTED_HISTORICAL
    is_synthetic_test_only = False
    method_id = "NAVAMANKA_BANDHA"
    revisit_policy = "PROHIBITED"
    coverage_policy = "REGION"
    supported_dimensions = {"rows_divisible_by": 9, "cols_divisible_by": 9}
    chapter_key_requirement = "OPTIONAL"
    submatrix_key_requirement = "OPTIONAL"

    def parameter_schema(self) -> dict:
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

    def generate_path(
        self,
        *,
        rows: int,
        cols: int,
        start: tuple[int, int],
        params: dict | None = None,
    ) -> list[tuple[int, int]]:
        r0, c0 = start
        p = params or {}
        direction = str(p.get("direction", "NORTH_EAST")).upper()
        step_dr, step_dc, cyc_dr, cyc_dc = _DIRECTION_DELTAS.get(direction, _DIRECTION_DELTAS["NORTH_EAST"])
        block_r = (r0 - 1) // 9
        block_c = (c0 - 1) // 9
        lr0 = (r0 - 1) % 9
        lc0 = (c0 - 1) % 9
        coords: list[tuple[int, int]] = []
        for k in range(9):
            lr_start = (lr0 + cyc_dr * k) % 9
            lc_start = (lc0 + cyc_dc * k) % 9
            for j in range(9):
                lr = (lr_start + step_dr * j) % 9
                lc = (lc_start + step_dc * j) % 9
                coords.append((block_r * 9 + lr + 1, block_c * 9 + lc + 1))
        return coords

    def explain_traversal(self, coords: list[tuple[int, int]], *, params: dict | None = None) -> str:
        if not coords:
            return "Empty Navamanka-Bandha traversal."
        br = (coords[0][0] - 1) // 9 + 1
        bc = (coords[0][1] - 1) // 9 + 1
        return (
            f"Navamanka-Bandha 9x9 submatrix ({br},{bc}) anti-diagonal sweep starting at "
            f"({coords[0][0]}, {coords[0][1]}) across {len(coords)} cells ending at ({coords[-1][0]}, {coords[-1][1]})."
        )
