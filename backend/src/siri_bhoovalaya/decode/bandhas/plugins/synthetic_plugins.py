"""Clearly labelled synthetic software-testing traversal plugins.

IMPORTANT RESEARCH-INTEGRITY NOTICE:
These plugins are strictly synthetic software-engineering fixtures for testing
Bandha registration, parameter validation, revisit/coverage policies, path
validation, and deterministic reproducibility. They are NEVER historical Siri
Bhoovalaya Bandha definitions and must never be presented as genuine historical decodings.
"""

from siri_bhoovalaya.decode.bandhas.base import BandhaPlugin


class SyntheticRowMajorPlugin(BandhaPlugin):
    name = "synthetic_row_major"
    version = "1.0.0"
    source_reference = "SYNTHETIC_SOFTWARE_TEST_ONLY"
    category = "SYNTHETIC_TEST"
    is_synthetic_test_only = True
    revisit_policy = "PROHIBITED"
    coverage_policy = "PARTIAL"
    supported_dimensions = {"min_rows": 1, "min_cols": 1}

    def parameter_schema(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "max_steps": {"type": "integer", "minimum": 1, "description": "Optional max step count"},
                "wrap_to_top": {"type": "boolean", "default": True},
            },
            "required": [],
        }

    def generate_path(
        self,
        *,
        rows: int,
        cols: int,
        start: tuple[int, int],
        params: dict,
    ) -> list[tuple[int, int]]:
        sr, sc = start
        wrap = bool(params.get("wrap_to_top", True))
        max_steps = params.get("max_steps")
        coords: list[tuple[int, int]] = []

        # Row-major starting from (sr, sc)
        for r in range(sr, rows + 1):
            c_start = sc if r == sr else 1
            for c in range(c_start, cols + 1):
                coords.append((r, c))
        if wrap:
            for r in range(1, sr + 1):
                c_end = sc - 1 if r == sr else cols
                for c in range(1, c_end + 1):
                    coords.append((r, c))

        if max_steps is not None:
            coords = coords[: int(max_steps)]
        return coords


class SyntheticSerpentinePlugin(BandhaPlugin):
    name = "synthetic_serpentine"
    version = "1.0.0"
    source_reference = "SYNTHETIC_SOFTWARE_TEST_ONLY"
    category = "SYNTHETIC_TEST"
    is_synthetic_test_only = True
    revisit_policy = "PROHIBITED"
    coverage_policy = "FULL_MATRIX"
    supported_dimensions = {"min_rows": 2, "min_cols": 2}

    def parameter_schema(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "max_steps": {"type": "integer", "minimum": 1},
            },
            "required": [],
        }

    def generate_path(
        self,
        *,
        rows: int,
        cols: int,
        start: tuple[int, int],
        params: dict,
    ) -> list[tuple[int, int]]:
        sr, sc = start
        # Deterministic boustrophedon (serpentine) starting at (sr, sc), then remaining rows
        row_order = list(range(sr, rows + 1)) + list(range(1, sr))
        coords: list[tuple[int, int]] = []
        for idx, r in enumerate(row_order):
            if idx == 0:
                right = list(range(sc, cols + 1))
                left = list(range(sc - 1, 0, -1))
                col_seq = right + left
            elif idx % 2 == 1:
                col_seq = list(range(cols, 0, -1))
            else:
                col_seq = list(range(1, cols + 1))
            for c in col_seq:
                coords.append((r, c))

        max_steps = params.get("max_steps")
        if max_steps is not None:
            coords = coords[: int(max_steps)]
        return coords


class SyntheticRevisitLoopPlugin(BandhaPlugin):
    """Synthetic plugin explicitly permitting revisits (for testing revisit policies)."""

    name = "synthetic_revisit_loop"
    version = "1.0.0"
    source_reference = "SYNTHETIC_SOFTWARE_TEST_ONLY"
    category = "SYNTHETIC_TEST"
    is_synthetic_test_only = True
    revisit_policy = "PERMITTED"
    coverage_policy = "FIXED_LENGTH"
    supported_dimensions = {"min_rows": 2, "min_cols": 2}

    def parameter_schema(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "steps": {"type": "integer", "minimum": 2, "default": 4},
            },
            "required": [],
        }

    def generate_path(
        self,
        *,
        rows: int,
        cols: int,
        start: tuple[int, int],
        params: dict,
    ) -> list[tuple[int, int]]:
        sr, sc = start
        steps = max(2, int(params.get("steps", 4)))
        nc = sc + 1 if sc < cols else max(1, sc - 1)
        path: list[tuple[int, int]] = []
        for i in range(steps):
            path.append((sr, sc) if i % 2 == 0 else (sr, nc))
        return path
