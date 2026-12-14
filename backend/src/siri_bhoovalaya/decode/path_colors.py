"""Source-accurate colour-coded traversal registry extracted from the supplied Siri Bhoovalaya PDF.

Every source colour record is sampled directly from the photographed traversal diagrams in:
  WhatsApp Image 2026-12-13 at 19.49.pdf (SHA-256: 44f67b073094d200678dae1df4dd93eadfd7bead0524fb6bca7faddea6fdf023)
  Pages: PDF p.6 (printed p.43), PDF p.13 (printed p.50), PDF p.21 (printed p.58)

Important epistemic rule:
  Colours are strictly visual attributes derived from the source diagrams to distinguish
  traversal paths and boundary markers. They NEVER alter traversal coordinates or numerical values,
  and no unverified mathematical or semantic meaning is fabricated for any colour.
"""

from __future__ import annotations

from typing import Any

# Digitized source colour observations from PDF p.6 (p.43), p.13 (p.50), p.21 (p.58)
SOURCE_COLOR_OBSERVATIONS: list[dict[str, Any]] = [
    {
        "color_id": "SRC_CRIMSON_RED",
        "original_color": "Crimson Red",
        "source_measured_hex": "#824F45",
        "display_hex": "#C0392B",
        "fill_hex": "#FDECEA",
        "associated_boundary_cells": [
            {"row": 1, "col": 14, "label": "1s"},
            {"row": 27, "col": 15, "label": "1s"},
            {"row": 14, "col": 1, "label": "1s"},
            {"row": 15, "col": 27, "label": "1s"},
            {"row": 2, "col": 13, "label": "1s"},
        ],
        "associated_traversal_path": "Primary Anti-Diagonal Band (1s — Adhyaya 1 Puta 1)",
        "source_pdf_page": 6,
        "printed_page": "43",
        "source_image_bbox": {"x": 385, "y": 339, "w": 981, "h": 1966},
        "verification_status": "SOURCE_EXTRACTED_VISUAL_OBSERVATION",
    },
    {
        "color_id": "SRC_EMERALD_GREEN",
        "original_color": "Emerald Green",
        "source_measured_hex": "#30654B",
        "display_hex": "#1E8449",
        "fill_hex": "#E9F7EF",
        "associated_boundary_cells": [
            {"row": 1, "col": 18, "label": "2s"},
            {"row": 17, "col": 1, "label": "2s"},
            {"row": 19, "col": 27, "label": "2s"},
            {"row": 27, "col": 19, "label": "2s"},
        ],
        "associated_traversal_path": "Secondary Anti-Diagonal Band (2s — Adhyaya 1 Puta 1)",
        "source_pdf_page": 6,
        "printed_page": "43",
        "source_image_bbox": {"x": 396, "y": 389, "w": 1004, "h": 1693},
        "verification_status": "SOURCE_EXTRACTED_VISUAL_OBSERVATION",
    },
    {
        "color_id": "SRC_ROYAL_BLUE",
        "original_color": "Royal Blue",
        "source_measured_hex": "#404F73",
        "display_hex": "#2471A3",
        "fill_hex": "#EBF5FB",
        "associated_boundary_cells": [
            {"row": 1, "col": 21, "label": "3s"},
            {"row": 21, "col": 1, "label": "3s"},
            {"row": 22, "col": 27, "label": "3s"},
            {"row": 27, "col": 22, "label": "3s"},
        ],
        "associated_traversal_path": "Tertiary Anti-Diagonal Band (3s — Adhyaya 1 Puta 1)",
        "source_pdf_page": 6,
        "printed_page": "43",
        "source_image_bbox": {"x": 404, "y": 284, "w": 972, "h": 1831},
        "verification_status": "SOURCE_EXTRACTED_VISUAL_OBSERVATION",
    },
    {
        "color_id": "SRC_WARM_OCHRE",
        "original_color": "Warm Ochre Orange",
        "source_measured_hex": "#A14430",
        "display_hex": "#CA6F1E",
        "fill_hex": "#FEF5E7",
        "associated_boundary_cells": [
            {"row": 1, "col": 26, "label": "4s"},
            {"row": 26, "col": 1, "label": "4s"},
            {"row": 26, "col": 27, "label": "4s"},
        ],
        "associated_traversal_path": "Quaternary Anti-Diagonal Band (4s — Adhyaya 1 Puta 1)",
        "source_pdf_page": 6,
        "printed_page": "43",
        "source_image_bbox": {"x": 384, "y": 515, "w": 1218, "h": 1878},
        "verification_status": "SOURCE_EXTRACTED_VISUAL_OBSERVATION",
    },
    {
        "color_id": "SRC_ROYAL_PURPLE",
        "original_color": "Royal Purple",
        "source_measured_hex": "#854871",
        "display_hex": "#7D3C98",
        "fill_hex": "#F5EEF8",
        "associated_boundary_cells": [
            {"row": 1, "col": 11, "label": "5s"},
            {"row": 11, "col": 1, "label": "5s"},
        ],
        "associated_traversal_path": "Fifth Anti-Diagonal Band (Puta 2–3 Diagrams, PDF p.13 & p.21)",
        "source_pdf_page": 21,
        "printed_page": "58",
        "source_image_bbox": {"x": 514, "y": 645, "w": 814, "h": 1498},
        "verification_status": "SOURCE_EXTRACTED_VISUAL_OBSERVATION",
    },
    {
        "color_id": "SRC_BOUNDARY_YELLOW",
        "original_color": "Yellow Boundary Band",
        "source_measured_hex": "#BAA80D",
        "display_hex": "#B7950B",
        "fill_hex": "#FEF9E7",
        "associated_boundary_cells": [],
        "associated_traversal_path": "Outer 1–27 Numbered Coordinate Boundary Frame (All Cakra Pages)",
        "source_pdf_page": 6,
        "printed_page": "43",
        "source_image_bbox": {"x": 321, "y": 337, "w": 1085, "h": 2165},
        "verification_status": "SOURCE_EXTRACTED_VISUAL_OBSERVATION",
    },
]

# Accessible extended palette for cycles beyond the 5 source-observed bands (never changes traversal rules)
_EXTENDED_ACCESSIBLE_PALETTE: list[dict[str, str]] = [
    {"color_id": "EXT_TEAL", "original_color": "Deep Teal", "display_hex": "#117A65", "fill_hex": "#E8F8F5", "source_measured_hex": "#117A65"},
    {"color_id": "EXT_INDIGO", "original_color": "Deep Indigo", "display_hex": "#34495E", "fill_hex": "#EBEDEF", "source_measured_hex": "#34495E"},
    {"color_id": "EXT_ROSE", "original_color": "Rose Magenta", "display_hex": "#B03A2E", "fill_hex": "#FDEDEC", "source_measured_hex": "#B03A2E"},
    {"color_id": "EXT_OLIVE", "original_color": "Olive Bronze", "display_hex": "#7D6608", "fill_hex": "#FEF9E7", "source_measured_hex": "#7D6608"},
    {"color_id": "EXT_COBALT", "original_color": "Cobalt Cyan", "display_hex": "#1F618D", "fill_hex": "#EBF5FB", "source_measured_hex": "#1F618D"},
]

_SOURCE_PATH_PALETTE: list[dict[str, Any]] = [
    c for c in SOURCE_COLOR_OBSERVATIONS if c["color_id"] != "SRC_BOUNDARY_YELLOW"
]

# Lookup map: (row, col) -> source colour record for explicitly coloured boundary cells
BOUNDARY_CELL_COLOR_MAP: dict[tuple[int, int], dict[str, Any]] = {}
for _obs in _SOURCE_PATH_PALETTE:
    for _bc in _obs["associated_boundary_cells"]:
        BOUNDARY_CELL_COLOR_MAP[(_bc["row"], _bc["col"])] = {
            "row": _bc["row"],
            "col": _bc["col"],
            "label": _bc["label"],
            "color_id": _obs["color_id"],
            "color_name": _obs["original_color"],
            "display_hex": _obs["display_hex"],
            "fill_hex": _obs["fill_hex"],
            "source_measured_hex": _obs["source_measured_hex"],
            "source_pdf_page": _obs["source_pdf_page"],
            "printed_page": _obs["printed_page"],
        }


def get_source_color_catalogue() -> dict[str, Any]:
    """Return the digitized source colour table and boundary cell colour associations."""
    return {
        "source_document": "WhatsApp Image 2026-12-13 at 19.49.pdf",
        "colors": SOURCE_COLOR_OBSERVATIONS,
        "boundary_markers": list(BOUNDARY_CELL_COLOR_MAP.values()),
    }


def _cycle_size_for_method(method_id: str, total_steps: int, rows: int, cols: int) -> int:
    mid = (method_id or "").upper()
    if mid == "NAVAMANKA_BANDHA":
        return 9
    if mid == "SHRENI_BANDHA":
        return max(1, min(cols, total_steps))
    if mid == "CAKRA_BANDHA":
        return max(1, cols)
    return max(1, total_steps)


def assign_path_colors(
    *,
    path_steps: list[dict[str, Any]],
    method_id: str,
    rows: int,
    cols: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Annotate ordered traversal steps with source-accurate colour-coded path metadata.

    Returns:
      - enriched `path_steps` (preserving exact coordinates & order untouched!)
      - `path_groups` (legend entries for each independent diagonal cycle/path)
      - `boundary_markers` (source-observed coloured boundary cells)
    """
    if not path_steps:
        return path_steps, [], list(BOUNDARY_CELL_COLOR_MAP.values())

    cycle_len = _cycle_size_for_method(method_id, len(path_steps), rows, cols)
    combined_palette = _SOURCE_PATH_PALETTE + _EXTENDED_ACCESSIBLE_PALETTE

    # If starting cell matches a known source-coloured boundary cell, anchor cycle 0 to that source colour
    start_coord = (int(path_steps[0]["row"]), int(path_steps[0]["col"]))
    start_offset = 0
    if start_coord in BOUNDARY_CELL_COLOR_MAP:
        target_cid = BOUNDARY_CELL_COLOR_MAP[start_coord]["color_id"]
        for i, pal in enumerate(combined_palette):
            if pal["color_id"] == target_cid:
                start_offset = i
                break

    path_groups: list[dict[str, Any]] = []
    coord_visit_paths: dict[tuple[int, int], list[dict[str, Any]]] = {}

    for idx, step in enumerate(path_steps):
        cyc_idx = idx // cycle_len
        pal = combined_palette[(start_offset + cyc_idx) % len(combined_palette)]
        pid = f"path-{cyc_idx + 1}"
        p_label = (
            f"Shreni Line {cyc_idx + 1}"
            if method_id.upper() in ("CAKRA_BANDHA", "SHRENI_BANDHA")
            else f"Navamanka Diagonal {cyc_idx + 1}"
        )

        # Detect toroidal wrap jump (when |dr| > 1 or |dc| > 1 from previous step in same path)
        is_wrap_jump = False
        if idx > 0 and (idx % cycle_len) != 0:
            prev = path_steps[idx - 1]
            if abs(int(step["row"]) - int(prev["row"])) > 1 or abs(int(step["col"]) - int(prev["col"])) > 1:
                is_wrap_jump = True

        r_cur, c_cur = int(step["row"]), int(step["col"])
        is_boundary = r_cur in (1, rows) or c_cur in (1, cols)

        step["path_id"] = pid
        step["path_index"] = cyc_idx + 1
        step["path_label"] = p_label
        step["path_color_hex"] = pal["display_hex"]
        step["path_fill_hex"] = pal["fill_hex"]
        step["source_measured_hex"] = pal["source_measured_hex"]
        step["color_name"] = pal["original_color"]
        step["is_boundary_cell"] = is_boundary
        step["is_wrap_jump"] = is_wrap_jump

        coord_visit_paths.setdefault((r_cur, c_cur), []).append(
            {"path_id": pid, "step": step["step"], "color_hex": pal["display_hex"]}
        )

        if idx % cycle_len == 0:
            end_i = min(idx + cycle_len - 1, len(path_steps) - 1)
            end_st = path_steps[end_i]
            path_groups.append(
                {
                    "path_id": pid,
                    "path_index": cyc_idx + 1,
                    "label": p_label,
                    "color_id": pal["color_id"],
                    "color_name": pal["original_color"],
                    "color_hex": pal["display_hex"],
                    "fill_hex": pal["fill_hex"],
                    "source_measured_hex": pal["source_measured_hex"],
                    "is_source_observed_color": pal["color_id"].startswith("SRC_"),
                    "step_start": step["step"],
                    "step_end": end_st["step"],
                    "cell_count": end_i - idx + 1,
                    "start_coord": {"row": r_cur, "col": c_cur},
                    "end_coord": {"row": int(end_st["row"]), "col": int(end_st["col"])},
                }
            )

    # Annotate cells visited by multiple paths or revisited
    for step in path_steps:
        key = (int(step["row"]), int(step["col"]))
        visits = coord_visit_paths.get(key, [])
        step["cell_path_associations"] = visits
        step["is_multi_path_cell"] = len({v["path_id"] for v in visits}) > 1

    return path_steps, path_groups, list(BOUNDARY_CELL_COLOR_MAP.values())
