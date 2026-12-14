"""Source-accurate colour-coded traversal registry backed by `decoder/specifications/colour_mappings.json`.

Every source colour record is sampled directly from the supplied Adhyaya 1 Chakra photographs
(Putas 1, 3–9; printed pp. 43, 58, 65, 72, 79, 86, 93, 100) and cross-referenced with the 69-page PDF.

Important epistemic rule:
  Colours are strictly visual path-identity attributes derived from the source diagrams.
  They NEVER determine cell numerical values or alter traversal coordinates.
"""

from __future__ import annotations

from typing import Any

from siri_bhoovalaya.decoder.specifications.traversal_registry import (
    get_colour_mappings,
    get_shloka_segments_puta1,
)

_COLOUR_SPEC = get_colour_mappings()
SOURCE_COLOR_OBSERVATIONS: list[dict[str, Any]] = list(_COLOUR_SPEC["colours"])
_COLOUR_BY_ID: dict[str, dict[str, Any]] = {c["color_id"]: c for c in SOURCE_COLOR_OBSERVATIONS}

# Accessible extended palette for arbitrary starts/cycles beyond the 9 source-observed colours
_EXTENDED_ACCESSIBLE_PALETTE: list[dict[str, str]] = [
    {"color_id": "EXT_TEAL", "original_color": "Deep Teal", "display_hex": "#117A65", "fill_hex": "#E8F8F5", "source_measured_hex": "#117A65"},
    {"color_id": "EXT_COBALT", "original_color": "Cobalt Cyan", "display_hex": "#1F618D", "fill_hex": "#EBF5FB", "source_measured_hex": "#1F618D"},
    {"color_id": "EXT_OLIVE", "original_color": "Olive Bronze", "display_hex": "#7D6608", "fill_hex": "#FEF9E7", "source_measured_hex": "#7D6608"},
]

_SOURCE_PATH_PALETTE: list[dict[str, Any]] = [
    c for c in SOURCE_COLOR_OBSERVATIONS if c["color_id"] != "SRC_BOUNDARY_YELLOW"
]

# Lookup map: (row, col) -> source colour record for explicitly coloured boundary & interior start cells
BOUNDARY_CELL_COLOR_MAP: dict[tuple[int, int], dict[str, Any]] = {}
for _obs in _SOURCE_PATH_PALETTE:
    for _bc in _obs.get("associated_boundary_cells", []):
        key = (int(_bc["row"]), int(_bc["col"]))
        if key not in BOUNDARY_CELL_COLOR_MAP:
            BOUNDARY_CELL_COLOR_MAP[key] = {
                "row": key[0],
                "col": key[1],
                "label": _bc["label"],
                "color_id": _obs["color_id"],
                "color_name": _obs["original_color"],
                "display_hex": _obs["display_hex"],
                "fill_hex": _obs["fill_hex"],
                "source_measured_hex": _obs["source_measured_hex"],
                "source_pdf_page": _obs["source_pdf_page"],
                "printed_page": _obs["printed_page"],
            }


def get_puta1_colour_paths() -> list[dict[str, Any]]:
    """Return the 8 source-verified Adhyaya 1 Puta 1 colour-coded paths with start/end coords and colours."""
    out: list[dict[str, Any]] = []
    for idx, seg in enumerate(get_shloka_segments_puta1(), start=1):
        pal = _COLOUR_BY_ID.get(seg["colour_id"], _SOURCE_PATH_PALETTE[0])
        lbl = f"Shloka {seg['shloka_label']}" if seg["shloka_label"] != "Title" else "Title / Colophon"
        s_start = int(seg["step_start"])
        s_end = int(seg["step_end"])
        start_c = seg["start"]
        end_c = seg["end"]
        sr = int(start_c["row"]) if isinstance(start_c, dict) else int(start_c[0])
        sc = int(start_c.get("col", start_c.get("column"))) if isinstance(start_c, dict) else int(start_c[1])
        er = int(end_c["row"]) if isinstance(end_c, dict) else int(end_c[0])
        ec = int(end_c.get("col", end_c.get("column"))) if isinstance(end_c, dict) else int(end_c[1])
        out.append(
            {
                "path_id": seg["path_id"],
                "path_index": idx,
                "shloka_label": seg["shloka_label"],
                "label": lbl,
                "color_id": pal["color_id"],
                "color_name": pal["original_color"],
                "color_hex": pal["display_hex"],
                "fill_hex": pal["fill_hex"],
                "source_measured_hex": pal["source_measured_hex"],
                "step_start": s_start,
                "step_end": s_end,
                "cell_count": s_end - s_start + 1,
                "start_coord": {"row": sr, "col": sc},
                "end_coord": {"row": er, "col": ec},
            }
        )
    return out


def get_source_color_catalogue() -> dict[str, Any]:
    """Return the digitized source colour table, boundary cell markers, and the 8 colour-coded Puta 1 paths."""
    return {
        "spec_version": _COLOUR_SPEC.get("spec_version", "colours-3.0.0"),
        "source_document": _COLOUR_SPEC.get("source_document"),
        "epistemic_note": _COLOUR_SPEC.get("epistemic_note"),
        "colors": SOURCE_COLOR_OBSERVATIONS,
        "boundary_markers": list(BOUNDARY_CELL_COLOR_MAP.values()),
        "shloka_paths": get_puta1_colour_paths(),
    }


def _cycle_size_for_method(method_id: str, total_steps: int, rows: int, cols: int) -> int:
    mid = (method_id or "").upper()
    if mid == "NAVAMANKA_BANDHA":
        return 9
    if mid == "SHRENI_BANDHA":
        return max(1, min(cols, total_steps))
    if mid in ("CHAKRA_BANDHA", "CAKRA_BANDHA"):
        return max(1, cols)
    return max(1, total_steps)


def assign_path_colors(
    *,
    path_steps: list[dict[str, Any]],
    method_id: str,
    rows: int,
    cols: int,
    direction: str = "NORTH_EAST",
    forced_colour_path: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Annotate ordered traversal steps with source-accurate colour-coded path metadata.

    For canonical 27×27 Chakra-Bandha starting at (1, 14) in NORTH_EAST direction, groups cells into
    the 8 source-verified Adhyaya 1 Puta 1 Shloka paths (`1S`, `2s`, `3s`, `4s`, `5s`, `6s`, `7s`, `Title`)
    with their exact sampled colours from printed p. 43 (IMG_20261214_085528970.webp).

    For other starting positions or Bandhas (`SHRENI_BANDHA`, `NAVAMANKA_BANDHA`), assigns consistent
    source-anchored per-diagonal colours while explicitly marking every vertical transition arrow (`↓`/`↑`)
    and toroidal boundary wrap jump.
    """
    if not path_steps:
        return path_steps, [], list(BOUNDARY_CELL_COLOR_MAP.values())

    mid = (method_id or "").upper()
    start_coord = (int(path_steps[0]["row"]), int(path_steps[0]["col"]))
    is_canonical_puta1 = (
        mid in ("CHAKRA_BANDHA", "CAKRA_BANDHA")
        and rows == 27
        and cols == 27
        and start_coord == (1, 14)
        and direction.upper() == "NORTH_EAST"
        and len(path_steps) == 729
    )

    path_groups: list[dict[str, Any]] = []
    coord_visit_paths: dict[tuple[int, int], list[dict[str, Any]]] = {}

    if forced_colour_path is not None:
        cid = forced_colour_path["color_id"]
        pal = _COLOUR_BY_ID.get(cid, _SOURCE_PATH_PALETTE[0])
        pid = forced_colour_path["path_id"]
        lbl = forced_colour_path["label"]
        for i, st in enumerate(path_steps):
            r_cur, c_cur = int(st["row"]), int(st["col"])
            is_wrap = bool(st.get("is_toroidal_wrap", False))
            if i > 0 and not st.get("is_arrow_transition"):
                prev = path_steps[i - 1]
                if abs(r_cur - int(prev["row"])) > 1 or abs(c_cur - int(prev["col"])) > 1:
                    is_wrap = True
            st["path_id"] = pid
            st["path_index"] = int(forced_colour_path.get("path_index", 1))
            st["path_label"] = lbl
            st["path_color_hex"] = pal["display_hex"]
            st["path_fill_hex"] = pal["fill_hex"]
            st["source_measured_hex"] = pal["source_measured_hex"]
            st["color_name"] = pal["original_color"]
            st["is_boundary_cell"] = r_cur in (1, rows) or c_cur in (1, cols)
            st["is_wrap_jump"] = is_wrap
            coord_visit_paths.setdefault((r_cur, c_cur), []).append(
                {"path_id": pid, "step": st["step"], "color_hex": pal["display_hex"]}
            )
        start_st = path_steps[0]
        end_st = path_steps[-1]
        path_groups.append(
            {
                "path_id": pid,
                "path_index": int(forced_colour_path.get("path_index", 1)),
                "label": lbl,
                "shloka_label": forced_colour_path.get("shloka_label"),
                "color_id": pal["color_id"],
                "color_name": pal["original_color"],
                "color_hex": pal["display_hex"],
                "fill_hex": pal["fill_hex"],
                "source_measured_hex": pal["source_measured_hex"],
                "is_source_observed_color": True,
                "step_start": 1,
                "step_end": len(path_steps),
                "cell_count": len(path_steps),
                "start_coord": {"row": int(start_st["row"]), "col": int(start_st["col"])},
                "end_coord": {"row": int(end_st["row"]), "col": int(end_st["col"])},
            }
        )
    elif is_canonical_puta1:
        shloka_segs = get_shloka_segments_puta1()
        for seg_idx, seg in enumerate(shloka_segs):
            s0 = int(seg["step_start"])
            s1 = int(seg["step_end"])
            cid = seg["colour_id"]
            pal = _COLOUR_BY_ID.get(cid, _SOURCE_PATH_PALETTE[0])
            pid = seg["path_id"]
            lbl = f"Shloka {seg['shloka_label']}" if seg["shloka_label"] != "Title" else "Title / Colophon"
            for i in range(s0 - 1, min(s1, len(path_steps))):
                st = path_steps[i]
                r_cur, c_cur = int(st["row"]), int(st["col"])
                is_wrap = bool(st.get("is_toroidal_wrap", False))
                if i > 0 and not st.get("is_arrow_transition"):
                    prev = path_steps[i - 1]
                    if abs(r_cur - int(prev["row"])) > 1 or abs(c_cur - int(prev["col"])) > 1:
                        is_wrap = True
                st["path_id"] = pid
                st["path_index"] = seg_idx + 1
                st["path_label"] = lbl
                st["path_color_hex"] = pal["display_hex"]
                st["path_fill_hex"] = pal["fill_hex"]
                st["source_measured_hex"] = pal["source_measured_hex"]
                st["color_name"] = pal["original_color"]
                st["is_boundary_cell"] = r_cur in (1, rows) or c_cur in (1, cols)
                st["is_wrap_jump"] = is_wrap
                coord_visit_paths.setdefault((r_cur, c_cur), []).append(
                    {"path_id": pid, "step": st["step"], "color_hex": pal["display_hex"]}
                )

            start_st = path_steps[s0 - 1]
            end_st = path_steps[min(s1 - 1, len(path_steps) - 1)]
            path_groups.append(
                {
                    "path_id": pid,
                    "path_index": seg_idx + 1,
                    "label": lbl,
                    "shloka_label": seg["shloka_label"],
                    "color_id": pal["color_id"],
                    "color_name": pal["original_color"],
                    "color_hex": pal["display_hex"],
                    "fill_hex": pal["fill_hex"],
                    "source_measured_hex": pal["source_measured_hex"],
                    "is_source_observed_color": True,
                    "step_start": s0,
                    "step_end": min(s1, len(path_steps)),
                    "cell_count": min(s1, len(path_steps)) - s0 + 1,
                    "start_coord": {"row": int(start_st["row"]), "col": int(start_st["col"])},
                    "end_coord": {"row": int(end_st["row"]), "col": int(end_st["col"])},
                }
            )
    else:
        cycle_len = _cycle_size_for_method(mid, len(path_steps), rows, cols)
        combined_palette = _SOURCE_PATH_PALETTE + _EXTENDED_ACCESSIBLE_PALETTE

        start_offset = 0
        if start_coord in BOUNDARY_CELL_COLOR_MAP:
            target_cid = BOUNDARY_CELL_COLOR_MAP[start_coord]["color_id"]
            for i, pal in enumerate(combined_palette):
                if pal["color_id"] == target_cid:
                    start_offset = i
                    break

        for idx, step in enumerate(path_steps):
            cyc_idx = idx // cycle_len
            pal = combined_palette[(start_offset + cyc_idx) % len(combined_palette)]
            pid = f"path-{cyc_idx + 1}"
            p_label = (
                f"Shreni Line {cyc_idx + 1}"
                if mid in ("CHAKRA_BANDHA", "CAKRA_BANDHA", "SHRENI_BANDHA")
                else f"Navamanka Diagonal {cyc_idx + 1}"
            )

            r_cur, c_cur = int(step["row"]), int(step["col"])
            is_wrap_jump = bool(step.get("is_toroidal_wrap", False))
            if idx > 0 and not step.get("is_arrow_transition"):
                prev = path_steps[idx - 1]
                if abs(r_cur - int(prev["row"])) > 1 or abs(c_cur - int(prev["col"])) > 1:
                    is_wrap_jump = True

            step["path_id"] = pid
            step["path_index"] = cyc_idx + 1
            step["path_label"] = p_label
            step["path_color_hex"] = pal["display_hex"]
            step["path_fill_hex"] = pal["fill_hex"]
            step["source_measured_hex"] = pal["source_measured_hex"]
            step["color_name"] = pal["original_color"]
            step["is_boundary_cell"] = r_cur in (1, rows) or c_cur in (1, cols)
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

    for step in path_steps:
        key = (int(step["row"]), int(step["col"]))
        visits = coord_visit_paths.get(key, [])
        step["cell_path_associations"] = visits
        step["is_multi_path_cell"] = len({v["path_id"] for v in visits}) > 1

    return path_steps, path_groups, list(BOUNDARY_CELL_COLOR_MAP.values())
