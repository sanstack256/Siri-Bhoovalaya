"""Complete Source-Reference Register for all 10 supplied Siri Bhoovalaya reference photographs.

IMPORTANT:
- Reference photographs are analyzed offline ONLY to construct and verify structured digital
  specifications. The runtime application NEVER embeds, serves, or depends on reference images.
- Every observation below was verified by high-resolution orientation-corrected inspection of
  the original uploaded files.
"""

from __future__ import annotations

from typing import Any

SOURCE_DIAGRAM_REGISTER: tuple[dict[str, Any], ...] = (
    {
        "source_id": "SRC_DIAG_ADHYAYA1_PUTA1",
        "filename": "IMG_20261214_085528970.webp",
        "printed_page": "43",
        "pdf_cross_reference_page": 6,
        "diagram_heading": "ಸಿರಿಭೂವಲಯ ಸಿದ್ಧಾಂತದ ಮಂಗಳ ಪಾಹುಡವು ವಿವರಣಾ ಭಾಷ್ಯ, ಅಧ್ಯಾಯ - ೧ | ಅಧ್ಯಾಯ 1 ಪುಟ 1 ಬಂಧ",
        "matrix_identity": "Adhyaya 1, Puta 1 (Chakra 1 — Mangala Pahudavu Opening Chakra)",
        "matrix_dimensions": [27, 27],
        "shloka_range": "1S–7s + Title (8 contiguous verse/colophon segments covering all 729 cells)",
        "chapter_key_mini_grid": {"label": "Chapter 1", "rows": 3, "cols": 3, "values": [[0, 0, 0], [0, 0, 0], [0, 0, 0]]},
        "visible_traversal_characteristics": (
            "27x27 yellow-framed Chakra grid with 45-degree SW->NE anti-diagonal lines wrapping toroidally across "
            "all four edges (row 1 <-> row 27, col 27 <-> col 1) and linked into one continuous 729-cell Hamiltonian "
            "path by 26 internal downward vertical transition arrows."
        ),
        "directional_mark_characteristics": {
            "boundary_exit_arrows": "Small NE-pointing arrowheads printed along Row 1 and Column 27 confirming SW->NE travel (Delta_r=-1, Delta_c=+1).",
            "internal_transition_arrows": (
                "26 vertical downward arrows (Delta_r=+1 mod 27, Delta_c=0) at (2,13)->(3,13), (4,12)->(5,12), "
                "(6,11)->(7,11), ..., (26,1)->(27,1), (1,27)->(2,27), (3,26)->(4,26), ..., (25,15)->(26,15)."
            ),
            "verse_termination_arrow": "Explicit red NE arrowhead terminating Shloka 1S at (20,25) ('ಉ' of 'ಜಿನಗೆರಗುವೆನು'), immediately preceding green Shloka 2s start at (19,26).",
        },
        "colour_annotations": (
            "8 distinct Shloka/colophon colour bands: 1S Crimson Red (#824F45), 2s Emerald Green (#30654B), "
            "3s Royal Blue (#404F73), 4s Warm Ochre (#A14430), 5s Burnt Maroon (#7E3B2B), 6s Slate Grey (#566573), "
            "7s Indigo Violet (#4A4E91), Title Terracotta Peach (#C87D55); Yellow 1..27 outer coordinate frame (#BAA80D)."
        ),
        "relevant_algorithms": ["CHAKRA_BANDHA", "SHRENI_BANDHA", "NAVAMANKA_BANDHA"],
        "confidence": "HIGH_SOURCE_VERIFIED",
        "unresolved_details": [
            "Meaning of the 0-filled 3x3 Chapter 1 mini-grid across different Adhyayas requires Chapter 2+ reference sheets."
        ],
    },
    {
        "source_id": "SRC_DIAG_ADHYAYA1_PUTA3",
        "filename": "IMG_20261214_085554220.webp",
        "printed_page": "58",
        "pdf_cross_reference_page": 21,
        "diagram_heading": "ಸಿರಿಭೂವಲಯ ಸಿದ್ಧಾಂತದ ಮಂಗಳ ಪಾಹುಡವು ವಿವರಣಾ ಭಾಷ್ಯ, ಅಧ್ಯಾಯ - ೧ | ಅಧ್ಯಾಯ 1 ಪುಟ 3 ಬಂಧ",
        "matrix_identity": "Adhyaya 1, Puta 3 (Chakra 3)",
        "matrix_dimensions": [27, 27],
        "shloka_range": "21s–33s (13 Shloka segments along the 27x27 Chakra)",
        "chapter_key_mini_grid": {"label": "Chapter 1", "rows": 3, "cols": 3, "values": [[0, 0, 0], [0, 0, 0], [0, 0, 0]]},
        "visible_traversal_characteristics": "Identical 27x27 SW->NE anti-diagonal toroidal sweep with coloured verse boundary pairs.",
        "directional_mark_characteristics": {
            "boundary_exit_arrows": "NE exit arrowheads along Row 1 and Column 27.",
            "internal_transition_arrows": "Identical 26 vertical downward arrows (2,13)->(3,13) .. (25,15)->(26,15).",
        },
        "colour_annotations": "Multi-colour verse markers including Crimson Red, Emerald Green, Royal Blue, Warm Ochre, Royal Purple (#854871), Slate Grey.",
        "relevant_algorithms": ["CHAKRA_BANDHA", "SHRENI_BANDHA"],
        "confidence": "HIGH_SOURCE_VERIFIED",
        "unresolved_details": ["Digital numerical matrix for Puta 3 is not yet ingested into PostgreSQL."],
    },
    {
        "source_id": "SRC_DIAG_ADHYAYA1_PUTA4",
        "filename": "IMG_20261214_085502591.webp",
        "printed_page": "65",
        "pdf_cross_reference_page": None,
        "diagram_heading": "ಸಿರಿಭೂವಲಯ ಸಿದ್ಧಾಂತದ ಮಂಗಳ ಪಾಹುಡವು ವಿವರಣಾ ಭಾಷ್ಯ, ಅಧ್ಯಾಯ - ೧ | ಅಧ್ಯಾಯ 1 ಪುಟ 4 ಬಂಧ",
        "matrix_identity": "Adhyaya 1, Puta 4 (Chakra 4)",
        "matrix_dimensions": [27, 27],
        "shloka_range": "33s–40s",
        "chapter_key_mini_grid": {"label": "Chapter 1", "rows": 3, "cols": 3, "values": [[0, 0, 0], [0, 0, 0], [0, 0, 0]]},
        "visible_traversal_characteristics": "27x27 SW->NE anti-diagonal toroidal Chakra with coloured verse markers (including interior green cell at (10,14)).",
        "directional_mark_characteristics": {
            "boundary_exit_arrows": "NE exit arrowheads along Row 1 and Column 27.",
            "internal_transition_arrows": "Identical 26 vertical downward transition arrows along the (2k+2, 14-k-1) staircase.",
        },
        "colour_annotations": "Crimson Red, Emerald Green, Royal Blue, Magenta/Purple, Olive/Brown boundary & interior verse markers.",
        "relevant_algorithms": ["CHAKRA_BANDHA", "SHRENI_BANDHA"],
        "confidence": "HIGH_SOURCE_VERIFIED",
        "unresolved_details": ["Digital numerical matrix for Puta 4 is not yet ingested into PostgreSQL."],
    },
    {
        "source_id": "SRC_DIAG_ADHYAYA1_PUTA5",
        "filename": "IMG_20261214_085441603.webp",
        "printed_page": "72",
        "pdf_cross_reference_page": None,
        "diagram_heading": "ಸಿರಿಭೂವಲಯ ಸಿದ್ಧಾಂತದ ಮಂಗಳ ಪಾಹುಡವು ವಿವರಣಾ ಭಾಷ್ಯ, ಅಧ್ಯಾಯ - ೧ | ಅಧ್ಯಾಯ 1 ಪುಟ 5 ಬಂಧ",
        "matrix_identity": "Adhyaya 1, Puta 5 (Chakra 5)",
        "matrix_dimensions": [27, 27],
        "shloka_range": "40s–47s",
        "chapter_key_mini_grid": {"label": "Chapter 1", "rows": 3, "cols": 3, "values": [[0, 0, 0], [0, 0, 0], [0, 0, 0]]},
        "visible_traversal_characteristics": "27x27 SW->NE anti-diagonal toroidal Chakra starting 40s at (1,14) red cell.",
        "directional_mark_characteristics": {
            "boundary_exit_arrows": "NE exit arrowheads along Row 1 and Column 27.",
            "internal_transition_arrows": "Identical 26 vertical downward arrows (2,13)->(3,13) .. (25,15)->(26,15).",
        },
        "colour_annotations": "Red (40s), Blue (41s), Green (42s), Magenta (43s), Orange (44s), Blue (45s), Ochre (46s), Green (47s).",
        "relevant_algorithms": ["CHAKRA_BANDHA", "SHRENI_BANDHA"],
        "confidence": "HIGH_SOURCE_VERIFIED",
        "unresolved_details": ["Digital numerical matrix for Puta 5 is not yet ingested into PostgreSQL."],
    },
    {
        "source_id": "SRC_DIAG_ADHYAYA1_PUTA6",
        "filename": "IMG_20261214_085406972.webp",
        "printed_page": "79",
        "pdf_cross_reference_page": None,
        "diagram_heading": "ಸಿರಿಭೂವಲಯ ಸಿದ್ಧಾಂತದ ಮಂಗಳ ಪಾಹುಡವು ವಿವರಣಾ ಭಾಷ್ಯ, ಅಧ್ಯಾಯ - ೧ | ಅಧ್ಯಾಯ 1 ಪುಟ 6 ಬಂಧ",
        "matrix_identity": "Adhyaya 1, Puta 6 (Chakra 6)",
        "matrix_dimensions": [27, 27],
        "shloka_range": "48s–64s",
        "chapter_key_mini_grid": {"label": "Chapter 1", "rows": 3, "cols": 3, "values": [[0, 0, 0], [0, 0, 0], [0, 0, 0]]},
        "visible_traversal_characteristics": "27x27 SW->NE anti-diagonal toroidal Chakra starting 48s at (1,14) blue cell with dense short-verse colour transitions.",
        "directional_mark_characteristics": {
            "boundary_exit_arrows": "NE exit arrowheads along Row 1 and Column 27.",
            "internal_transition_arrows": "Identical 26 vertical downward arrows (2,13)->(3,13) .. (25,15)->(26,15).",
        },
        "colour_annotations": "Multi-colour short-Shloka bands across cols 1..27 (48s..64s).",
        "relevant_algorithms": ["CHAKRA_BANDHA", "SHRENI_BANDHA"],
        "confidence": "HIGH_SOURCE_VERIFIED",
        "unresolved_details": ["Digital numerical matrix for Puta 6 is not yet ingested into PostgreSQL."],
    },
    {
        "source_id": "SRC_DIAG_ADHYAYA1_PUTA7",
        "filename": "IMG_20261214_085612309.webp",
        "printed_page": "86",
        "pdf_cross_reference_page": None,
        "diagram_heading": "ಸಿರಿಭೂವಲಯ ಸಿದ್ಧಾಂತದ ಮಂಗಳ ಪಾಹುಡವು ವಿವರಣಾ ಭಾಷ್ಯ, ಅಧ್ಯಾಯ - ೧ | ಅಧ್ಯಾಯ 1 ಪುಟ 7 ಬಂಧ",
        "matrix_identity": "Adhyaya 1, Puta 7 (Chakra 7)",
        "matrix_dimensions": [27, 27],
        "shloka_range": "65s–79s",
        "chapter_key_mini_grid": {"label": "Chapter 1", "rows": 3, "cols": 3, "values": [[0, 0, 0], [0, 0, 0], [0, 0, 0]]},
        "visible_traversal_characteristics": "27x27 SW->NE anti-diagonal toroidal Chakra starting 65s at (1,14) red cell.",
        "directional_mark_characteristics": {
            "boundary_exit_arrows": "NE exit arrowheads along Row 1 and Column 27.",
            "internal_transition_arrows": "Identical 26 vertical downward arrows (2,13)->(3,13) .. (25,15)->(26,15).",
        },
        "colour_annotations": "Red (65s), Blue (66s), Red (67s), Green (69s–70s), Dark Green (72s), Ochre (75s), Green (76s–77s), Blue (78s), Magenta (79s).",
        "relevant_algorithms": ["CHAKRA_BANDHA", "SHRENI_BANDHA"],
        "confidence": "HIGH_SOURCE_VERIFIED",
        "unresolved_details": ["Digital numerical matrix for Puta 7 is not yet ingested into PostgreSQL."],
    },
    {
        "source_id": "SRC_DIAG_ADHYAYA1_PUTA8",
        "filename": "IMG_20261214_085633483.webp",
        "printed_page": "93",
        "pdf_cross_reference_page": None,
        "diagram_heading": "ಸಿರಿಭೂವಲಯ ಸಿದ್ಧಾಂತದ ಮಂಗಳ ಪಾಹುಡವು ವಿವರಣಾ ಭಾಷ್ಯ, ಅಧ್ಯಾಯ - ೧ | ಅಧ್ಯಾಯ 1 ಪುಟ 8 ಬಂಧ",
        "matrix_identity": "Adhyaya 1, Puta 8 (Chakra 8)",
        "matrix_dimensions": [27, 27],
        "shloka_range": "79s–97s",
        "chapter_key_mini_grid": {"label": "Chapter 1", "rows": 3, "cols": 3, "values": [[0, 0, 0], [0, 0, 0], [0, 0, 0]]},
        "visible_traversal_characteristics": "27x27 SW->NE anti-diagonal toroidal Chakra starting 79s at (1,14) magenta cell.",
        "directional_mark_characteristics": {
            "boundary_exit_arrows": "NE exit arrowheads along Row 1 and Column 27.",
            "internal_transition_arrows": "Identical 26 vertical downward arrows (2,13)->(3,13) .. (25,15)->(26,15).",
        },
        "colour_annotations": "Magenta (79s), Green (80s), Blue (81s), Brown (82s), Green (83s), Blue (84s), Magenta (86s), Green (87s–97s).",
        "relevant_algorithms": ["CHAKRA_BANDHA", "SHRENI_BANDHA"],
        "confidence": "HIGH_SOURCE_VERIFIED",
        "unresolved_details": ["Digital numerical matrix for Puta 8 is not yet ingested into PostgreSQL."],
    },
    {
        "source_id": "SRC_DIAG_ADHYAYA1_PUTA9",
        "filename": "IMG_20261214_085318347.webp",
        "printed_page": "100",
        "pdf_cross_reference_page": None,
        "diagram_heading": "ಸಿರಿಭೂವಲಯ ಸಿದ್ಧಾಂತದ ಮಂಗಳ ಪಾಹುಡವು ವಿವರಣಾ ಭಾಷ್ಯ, ಅಧ್ಯಾಯ - ೧ | ಅಧ್ಯಾಯ 1 ಪುಟ 9 ಬಂಧ",
        "matrix_identity": "Adhyaya 1, Puta 9 (Chakra 9)",
        "matrix_dimensions": [27, 27],
        "shloka_range": "98s–125s",
        "chapter_key_mini_grid": {"label": "Chapter 1", "rows": 3, "cols": 3, "values": [[0, 0, 0], [0, 0, 0], [0, 0, 0]]},
        "visible_traversal_characteristics": "27x27 SW->NE anti-diagonal toroidal Chakra concluding Adhyaya 1 (up to Shloka 125s).",
        "directional_mark_characteristics": {
            "boundary_exit_arrows": "NE exit arrowheads along Row 1 and Column 27.",
            "internal_transition_arrows": "Identical 26 vertical downward arrows (2,13)->(3,13) .. (25,15)->(26,15).",
        },
        "colour_annotations": "Green (98s), Red (99s), Blue (100s), Green (102s), Orange (104s), Magenta (106s), Green (107s–125s).",
        "relevant_algorithms": ["CHAKRA_BANDHA", "SHRENI_BANDHA"],
        "confidence": "HIGH_SOURCE_VERIFIED",
        "unresolved_details": ["Digital numerical matrix for Puta 9 is not yet ingested into PostgreSQL."],
    },
    {
        "source_id": "SRC_REF_64_SYMBOLS_P38",
        "filename": "WhatsApp Image 2026-12-13 at 19.50.13 (3).webp",
        "printed_page": "38",
        "pdf_cross_reference_page": 1,
        "diagram_heading": "64 ಸಂಖ್ಯೆಗಳಲ್ಲಿ ಅಕ್ಷರಗಳು",
        "matrix_identity": "Canonical 1–64 Numerical-to-Kannada Phonetic Reference Table",
        "matrix_dimensions": [32, 2],
        "shloka_range": "Numeric IDs 1–64",
        "chapter_key_mini_grid": None,
        "visible_traversal_characteristics": "Two-column numbered reference table (1–32 left column, 33–64 right column).",
        "directional_mark_characteristics": None,
        "colour_annotations": "Monochrome printed reference chart.",
        "relevant_algorithms": ["CHAKRA_BANDHA", "SHRENI_BANDHA", "NAVAMANKA_BANDHA"],
        "confidence": "HIGH_SOURCE_VERIFIED",
        "unresolved_details": [
            "Entry #63 prints a dotted-circle + tofu rectangle (◌□) due to the book's print font lacking the Kannada Jihvamuliya glyph (U+0CF1 ೱ); preserved explicitly as PENDING_PRINT_FONT_CONFIRMATION.",
            "Entries #13, #14, #15 explicitly print retroflex consonant ಳ್, ಳ್೨, ಳ್೩ (NOT vocalic ಌ/ೡ).",
        ],
    },
    {
        "source_id": "SRC_AUDIT_SCREENSHOT_SECTION_B",
        "filename": "Screenshot 2026-12-14 at 11.52.23 PM.webp",
        "printed_page": None,
        "pdf_cross_reference_page": None,
        "diagram_heading": "SECTION B — DECODED ORIGINAL TEXT (KANNADA UNICODE NFC) [Diagnostic Audit Capture]",
        "matrix_identity": "Application diagnostic capture showing Navamanka-Bandha 81-cell output prior to correction",
        "matrix_dimensions": [9, 9],
        "shloka_range": "Diagnostic capture (81 phonemes)",
        "chapter_key_mini_grid": None,
        "visible_traversal_characteristics": (
            "Demonstrated two distinct root causes: (1) Category E mapping error where #13 was mapped to vocalic ಌ/ೡ "
            "instead of retroflex consonant ಳ್, turning 'ಒಳು ಪೇಳ್ದ' into 'ಒೡಉಪೇೡದ' and 'ಓಳೋನಿ' into 'ಓೡಓನಿ'; "
            "(2) Navamanka 9x9 quadrant slicing splitting 27x27 Chakra words across block boundaries."
        ),
        "directional_mark_characteristics": None,
        "colour_annotations": None,
        "relevant_algorithms": ["NAVAMANKA_BANDHA"],
        "confidence": "DIAGNOSTIC_VERIFIED",
        "unresolved_details": [],
    },
)
