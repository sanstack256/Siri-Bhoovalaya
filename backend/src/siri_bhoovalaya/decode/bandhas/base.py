"""Typed BandhaPlugin interface and TraversalStep domain contract."""

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class TraversalStep:
    index: int  # 1-based step index
    row: int  # 1-based display row
    col: int  # 1-based display column
    cell_id: str | None = None
    value: str | None = None
    cell_review_status: str = "MISSING"
    direction_from_prev: str | None = None
    is_revisit: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


class BandhaPlugin(ABC):
    """Independent, deterministic, versioned Bandha traversal plugin contract."""

    name: str
    version: str
    source_reference: str
    is_synthetic_test_only: bool = False
    revisit_policy: str = "PROHIBITED"  # PROHIBITED | PERMITTED | REQUIRED | CONDITIONAL
    coverage_policy: str = "FULL_MATRIX"  # FULL_MATRIX | PARTIAL | FIXED_LENGTH | REGION
    supported_dimensions: dict = {"min_rows": 1, "min_cols": 1}

    @abstractmethod
    def parameter_schema(self) -> dict:
        """Return JSON-schema-like parameter specification."""

    @abstractmethod
    def generate_path(
        self,
        *,
        rows: int,
        cols: int,
        start: tuple[int, int],  # 1-based (row, col)
        params: dict,
    ) -> list[tuple[int, int]]:
        """Deterministically generate ordered 1-based (row, col) coordinates."""

    def validate(
        self,
        path: list[tuple[int, int]],
        *,
        rows: int,
        cols: int,
        params: dict | None = None,
    ) -> dict:
        """Plugin-specific validation checks (supplemented by independent path validator)."""
        return {
            "plugin_name": self.name,
            "plugin_version": self.version,
            "valid": len(path) > 0,
            "errors": [] if path else ["Plugin produced empty path."],
            "warnings": [],
        }

    def validate_parameters(self, params: dict) -> list[str]:
        schema = self.parameter_schema()
        errors: list[str] = []
        allowed = set(schema.get("properties", {}).keys())
        for k in params:
            if k not in allowed:
                errors.append(f"Unknown parameter '{k}' for plugin {self.name}@{self.version}.")
        for req in schema.get("required", []):
            if req not in params:
                errors.append(f"Missing required parameter '{req}' for plugin {self.name}@{self.version}.")
        return errors
