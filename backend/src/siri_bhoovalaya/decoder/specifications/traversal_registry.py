"""Authoritative versioned loader for source-verified Siri Bhoovalaya specifications.

All specifications in this directory are derived offline from high-resolution visual inspection
of the supplied reference photographs (Adhyaya 1 Putas 1, 3–9 & printed p.38 64-symbol table)
and the 69-page reference PDF. The runtime decoder loads these static, version-controlled JSON
specifications deterministically — NEVER calling an LLM or running CV at traversal time.
"""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
from typing import Any

from siri_bhoovalaya.decoder.specifications.source_diagrams import SOURCE_DIAGRAM_REGISTER

SPEC_VERSION = "spec-3.1.0"
_SPEC_DIR = Path(__file__).resolve().parent


@lru_cache(maxsize=8)
def _load_json(filename: str) -> dict[str, Any]:
    path = _SPEC_DIR / filename
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def get_source_diagram_register() -> list[dict[str, Any]]:
    return [dict(item) for item in SOURCE_DIAGRAM_REGISTER]


def get_symbol_table_64() -> dict[str, Any]:
    return _load_json("symbol_table_64.json")


def get_directional_edges() -> dict[str, Any]:
    return _load_json("directional_edges.json")


def get_colour_mappings() -> dict[str, Any]:
    return _load_json("colour_mappings.json")


def get_boundary_annotations() -> dict[str, Any]:
    return _load_json("boundary_annotations.json")


def get_golden_paths() -> dict[str, Any]:
    return _load_json("golden_paths.json")


def get_chakra_1_numerical_p39() -> dict[str, Any]:
    return _load_json("chakra_1_numerical_p39.json")


def get_shloka_segments_puta1() -> list[dict[str, Any]]:
    """Return the 8 verified Adhyaya 1 Puta 1 Shloka path definitions (1S–7s + Title)."""
    return list(get_directional_edges()["graphs"]["CHAKRA_BANDHA"]["paths"])
