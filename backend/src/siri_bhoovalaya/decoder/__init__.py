"""Authoritative source-verified Siri Bhoovalaya decoder package.

Contains version-controlled traversal specifications derived from direct inspection of the
supplied Siri Bhoovalaya Adhyaya 1 Bandha diagrams (Putas 1, 3–9) and the p.38 64-symbol
phonetic reference ("64 ಸಂಖ್ಯೆಗಳಲ್ಲಿ ಅಕ್ಷರಗಳು"), together with deterministic Bandha
implementations (`chakra_bandha`, `shreni_bandha`, `navamanka_bandha`).
"""

from siri_bhoovalaya.decoder.specifications.traversal_registry import (
    SPEC_VERSION,
    get_boundary_annotations,
    get_colour_mappings,
    get_directional_edges,
    get_golden_paths,
    get_source_diagram_register,
    get_symbol_table_64,
)

__all__ = [
    "SPEC_VERSION",
    "get_boundary_annotations",
    "get_colour_mappings",
    "get_directional_edges",
    "get_golden_paths",
    "get_source_diagram_register",
    "get_symbol_table_64",
]
