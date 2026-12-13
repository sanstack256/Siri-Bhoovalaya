"""Typed BandhaPlugin interface, plugin categories and TraversalStep domain contract.

Three mutually exclusive plugin categories are enforced at class-definition time:

* ``DOCUMENTED_HISTORICAL`` - implements a rule established by a cited source AND backed by an
  ``ESTABLISHED`` entry in ``decode.specification`` (see that module for what "established" means).
* ``RESEARCH_DRAFT`` - a hypothesised rule under investigation. Never usable for verified decoding.
* ``SYNTHETIC_TEST`` - a software-engineering fixture. Never a historical Bandha.
"""

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass

CATEGORY_DOCUMENTED_HISTORICAL = "DOCUMENTED_HISTORICAL"
CATEGORY_RESEARCH_DRAFT = "RESEARCH_DRAFT"
CATEGORY_SYNTHETIC_TEST = "SYNTHETIC_TEST"
PLUGIN_CATEGORIES = (
    CATEGORY_DOCUMENTED_HISTORICAL,
    CATEGORY_RESEARCH_DRAFT,
    CATEGORY_SYNTHETIC_TEST,
)

REVISIT_POLICIES = ("PROHIBITED", "PERMITTED", "REQUIRED", "CONDITIONAL")
COVERAGE_POLICIES = ("FULL_MATRIX", "PARTIAL", "FIXED_LENGTH", "REGION")
KEY_REQUIREMENTS = ("REQUIRED", "OPTIONAL", "NOT_APPLICABLE")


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


def direction_between(prev: tuple[int, int], cur: tuple[int, int]) -> str:
    """Pure geometric description of a move (descriptive only; never implies historical meaning)."""
    dr, dc = cur[0] - prev[0], cur[1] - prev[1]
    if dr == 0 and dc == 0:
        return "STAY"
    names = {
        (-1, 0): "UP",
        (1, 0): "DOWN",
        (0, -1): "LEFT",
        (0, 1): "RIGHT",
        (-1, -1): "UP_LEFT",
        (-1, 1): "UP_RIGHT",
        (1, -1): "DOWN_LEFT",
        (1, 1): "DOWN_RIGHT",
    }
    if (dr, dc) in names:
        return names[(dr, dc)]
    return f"JUMP({dr:+d},{dc:+d})"


class BandhaPlugin(ABC):
    """Independent, deterministic, versioned Bandha traversal plugin contract."""

    name: str
    version: str
    source_reference: str
    category: str = CATEGORY_RESEARCH_DRAFT
    is_synthetic_test_only: bool = False
    # Identifier of the formal DecodingMethodSpec this plugin implements (required for historical plugins)
    method_id: str | None = None
    revisit_policy: str = "PROHIBITED"
    coverage_policy: str = "FULL_MATRIX"
    supported_dimensions: dict = {"min_rows": 1, "min_cols": 1}
    # Chapter/submatrix key requirements are declared, never defaulted.
    chapter_key_requirement: str = "NOT_APPLICABLE"
    submatrix_key_requirement: str = "NOT_APPLICABLE"

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if getattr(cls, "__abstractmethods__", None):
            return  # intermediate abstract class
        cat = cls.category
        if cat not in PLUGIN_CATEGORIES:
            raise TypeError(f"{cls.__name__}: unknown plugin category {cat!r}.")
        if (cat == CATEGORY_SYNTHETIC_TEST) != bool(cls.is_synthetic_test_only):
            raise TypeError(
                f"{cls.__name__}: category SYNTHETIC_TEST and is_synthetic_test_only must agree."
            )
        if cls.revisit_policy not in REVISIT_POLICIES:
            raise TypeError(f"{cls.__name__}: invalid revisit_policy {cls.revisit_policy!r}.")
        if cls.coverage_policy not in COVERAGE_POLICIES:
            raise TypeError(f"{cls.__name__}: invalid coverage_policy {cls.coverage_policy!r}.")
        for attr in ("chapter_key_requirement", "submatrix_key_requirement"):
            if getattr(cls, attr) not in KEY_REQUIREMENTS:
                raise TypeError(f"{cls.__name__}: invalid {attr}.")
        if cat == CATEGORY_DOCUMENTED_HISTORICAL:
            if not cls.method_id:
                raise TypeError(f"{cls.__name__}: historical plugins must declare method_id.")
            if str(cls.source_reference).upper().startswith("SYNTHETIC"):
                raise TypeError(f"{cls.__name__}: historical plugins need a real source_reference.")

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

    def validate_start(self, *, rows: int, cols: int, start: tuple[int, int], params: dict) -> list[str]:
        """Starting-position requirements. Default: only bounds. Documented methods may narrow this."""
        r, c = start
        errs: list[str] = []
        if not (1 <= r <= rows and 1 <= c <= cols):
            errs.append(f"Start {list(start)} is outside the {rows}x{cols} matrix (1-based).")
        return errs

    def explain_traversal(self, path: list[tuple[int, int]], *, params: dict | None = None) -> dict:
        """Human-readable, strictly descriptive explanation of a generated path."""
        steps = []
        for i, pt in enumerate(path):
            steps.append(
                {
                    "index": i + 1,
                    "row": pt[0],
                    "col": pt[1],
                    "direction_from_prev": direction_between(path[i - 1], pt) if i else None,
                }
            )
        return {
            "plugin": f"{self.name}@{self.version}",
            "category": self.category,
            "rule_source": self.source_reference,
            "step_count": len(path),
            "steps": steps,
            "disclaimer": (
                "Directions are geometric descriptions of the generated path only; they carry no "
                "historical meaning unless the plugin category is DOCUMENTED_HISTORICAL."
            ),
        }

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
        props = schema.get("properties", {})
        for k in params:
            if k not in props:
                errors.append(f"Unknown parameter '{k}' for plugin {self.name}@{self.version}.")
        for req in schema.get("required", []):
            if req not in params:
                errors.append(f"Missing required parameter '{req}' for plugin {self.name}@{self.version}.")
        for k, spec in props.items():
            if k in params and isinstance(spec, dict):
                v = params[k]
                t = spec.get("type")
                if t == "integer" and (not isinstance(v, int) or isinstance(v, bool)):
                    errors.append(f"Parameter '{k}' must be an integer.")
                    continue
                if t == "boolean" and not isinstance(v, bool):
                    errors.append(f"Parameter '{k}' must be a boolean.")
                    continue
                if t == "integer" and "minimum" in spec and v < spec["minimum"]:
                    errors.append(f"Parameter '{k}' must be >= {spec['minimum']}.")
                if "enum" in spec and v not in spec["enum"]:
                    errors.append(f"Parameter '{k}' must be one of {spec['enum']}.")
        return errors

    def descriptor(self) -> dict:
        """Deterministic, serialisable declaration of the plugin's exact behaviour."""
        return {
            "name": self.name,
            "version": self.version,
            "category": self.category,
            "method_id": self.method_id,
            "source_reference": self.source_reference,
            "is_synthetic_test_only": self.is_synthetic_test_only,
            "revisit_policy": self.revisit_policy,
            "coverage_policy": self.coverage_policy,
            "supported_dimensions": self.supported_dimensions,
            "chapter_key_requirement": self.chapter_key_requirement,
            "submatrix_key_requirement": self.submatrix_key_requirement,
            "parameter_schema": self.parameter_schema(),
        }
