"""Independent Golden Cross-Check & Regression Tests for Source-Verified Siri Bhoovalaya Decoder.

Covers Parts 1–15:
  - Source-diagram register completeness (all 10 supplied reference photographs).
  - Exact 64-symbol mapping from p.38 ("64 ಸಂಖ್ಯೆಗಳಲ್ಲಿ ಅಕ್ಷರಗಳು"), incl. #13=ಳ್, #14=ಳ್೨, #15=ಳ್೩.
  - Independent golden path verification for ChakraBandha, ShreniBandha, and NavamankaBandha.
  - Exact verification of all 26 printed downward vertical transition arrows (↓).
  - All 4 directional sweeps & invalid coordinate rejection.
  - Exact 8-Shloka Adhyaya 1 Puta 1 colour-coded path verification (1S–7s + Title = 729 cells).
  - Cell-by-cell Kannada akshara provenance (`character_trace`).
  - Zero remaining user-facing "Cakra" spelling in primary frontend files.
"""

from pathlib import Path
import unicodedata
import pytest

from siri_bhoovalaya.decode.kannada_composer import (
    REFERENCE_1_64_SYMBOL_TABLE,
    REFERENCE_BY_NUMBER,
    compose_kannada_aksharas_with_trace,
    validate_kannada_unicode,
)
from siri_bhoovalaya.decode.path_colors import assign_path_colors
from siri_bhoovalaya.decoder.bandhas import ChakraBandha, NavamankaBandha, ShreniBandha
from siri_bhoovalaya.decoder.specifications.traversal_registry import (
    get_boundary_annotations,
    get_chakra_1_numerical_p39,
    get_colour_mappings,
    get_directional_edges,
    get_golden_paths,
    get_source_diagram_register,
    get_symbol_table_64,
)


@pytest.mark.unit
def test_all_10_source_diagrams_registered_with_directional_evidence() -> None:
    register = get_source_diagram_register()
    assert len(register) == 10
    filenames = {item["filename"] for item in register}
    expected_files = {
        "IMG_20261214_085318347.webp",
        "IMG_20261214_085406972.webp",
        "IMG_20261214_085441603.webp",
        "IMG_20261214_085502591.webp",
        "IMG_20261214_085528970.webp",
        "IMG_20261214_085554220.webp",
        "IMG_20261214_085612309.webp",
        "IMG_20261214_085633483.webp",
        "Screenshot 2026-12-14 at 11.52.23 PM.webp",
        "WhatsApp Image 2026-12-13 at 19.50.13 (3).webp",
    }
    assert filenames == expected_files


@pytest.mark.unit
def test_64_symbol_reference_p38_complete_and_slot13_retroflex_la() -> None:
    spec = get_symbol_table_64()
    entries = spec["entries"]
    assert len(entries) == 64
    ids = [e["numeric_id"] for e in entries]
    assert ids == list(range(1, 65))
    assert len(set(ids)) == 64

    for e in entries:
        assert e["source_id"] == "SRC_REF_64_SYMBOLS_P38"
        assert e["nfc_form"] == unicodedata.normalize("NFC", e["nfc_form"])
        assert len(e["unicode_codepoints"]) >= 1
        assert e["phonetic_form"]
        assert e["transliteration"]

    # Critical p.38 verification: #13, #14, #15 are retroflex consonant ಳ್, ಳ್೨, ಳ್೩ (NOT vocalic ಌ/ೡ!)
    assert REFERENCE_BY_NUMBER[13].kannada == "ಳ್"
    assert REFERENCE_BY_NUMBER[13].category == "CONSONANT"
    assert REFERENCE_BY_NUMBER[14].kannada == "ಳ್೨"
    assert REFERENCE_BY_NUMBER[15].kannada == "ಳ್೩"
    assert REFERENCE_BY_NUMBER[63].verification_status == "PENDING_PRINT_FONT_CONFIRMATION"
    assert len(REFERENCE_1_64_SYMBOL_TABLE) == 64

    # Verify real Old Kannada words using #13 (ಳ್) compose cleanly without ಌ/ೡ corruption
    # ಒಳು = [22 (ಒ), 13 (ಳ್), 7 (ಉ)]
    # ಪೇಳ್ದ = [48 (ಪ್), 17 (ಏ), 13 (ಳ್), 45 (ದ್), 1 (ಅ)]
    steps = [
        {"step": i + 1, "row": 1, "col": i + 1, "value": str(n), "decoded_character": REFERENCE_BY_NUMBER[n].kannada, "phonetic_unit": REFERENCE_BY_NUMBER[n].transliteration, "mapping_id": f"m-{n}"}
        for i, n in enumerate([22, 13, 7])
    ]
    text_olu, trace_olu = compose_kannada_aksharas_with_trace(steps)
    assert text_olu == "ಒಳು"
    assert validate_kannada_unicode(text_olu)["is_valid"] is True
    assert trace_olu[1]["text"] == "ಳು"
    assert trace_olu[1]["source_steps"] == [2, 3]
    assert trace_olu[1]["source_values"] == ["13", "7"]

    steps_pelda = [
        {"step": i + 1, "row": 2, "col": i + 1, "value": str(n), "decoded_character": REFERENCE_BY_NUMBER[n].kannada, "phonetic_unit": REFERENCE_BY_NUMBER[n].transliteration, "mapping_id": f"m-{n}"}
        for i, n in enumerate([48, 17, 13, 45, 1])
    ]
    text_pelda, trace_pelda = compose_kannada_aksharas_with_trace(steps_pelda)
    assert text_pelda == "ಪೇಳ್ದ"
    assert validate_kannada_unicode(text_pelda)["is_valid"] is True
    assert trace_pelda[0]["text"] == "ಪೇ"
    assert trace_pelda[0]["source_steps"] == [1, 2]
    assert trace_pelda[1]["text"] == "ಳ್ದ"
    assert trace_pelda[1]["source_steps"] == [3, 4, 5]


@pytest.mark.unit
def test_independent_golden_paths_and_26_down_arrows() -> None:
    golden = {g["test_id"]: g for g in get_golden_paths()["golden_tests"]}
    edges_spec = get_directional_edges()
    assert len(edges_spec["verified_internal_down_arrows"]) == 26

    # 1. CHAKRA_BANDHA independent golden cross-check
    g_chakra = golden["GOLDEN_CHAKRA_ADHYAYA1_SHLOKA_1S"]
    chakra = ChakraBandha()
    d_steps = chakra.generate_directed_steps(rows=27, cols=27, start=(1, 14), params={"direction": "NORTH_EAST"})
    coords = [[s["row"], s["col"]] for s in d_steps]
    assert len(coords) == 729
    assert len({tuple(pt) for pt in coords}) == 729
    assert coords[:15] == g_chakra["expected_first_15_coords"]
    assert coords[-1] == g_chakra["expected_final_coord"]
    assert coords[95] == g_chakra["expected_shloka_1S_end"]["coord"]  # step 96 = (20, 25)
    assert coords[96] == g_chakra["expected_shloka_2s_start"]["coord"]  # step 97 = (19, 26)

    for arr in g_chakra["expected_down_arrow_transitions"]:
        s_from = arr["step_from"]
        s_to = arr["step_to"]
        assert coords[s_from - 1] == arr["from"]
        assert coords[s_to - 1] == arr["to"]
        assert d_steps[s_to - 1]["is_arrow_transition"] is True
        assert d_steps[s_to - 1]["edge_type_from_prev"] == "INTERNAL_DOWN_ARROW"

    # All 4 directions must produce distinct exact 729-cell bijections
    dir_paths = {}
    for direction in ("NORTH_EAST", "SOUTH_WEST", "SOUTH_EAST", "NORTH_WEST"):
        p = chakra.generate_path(rows=27, cols=27, start=(1, 14), params={"direction": direction})
        assert len(p) == 729
        assert len(set(p)) == 729
        dir_paths[direction] = p
    assert len({tuple(v[:10]) for v in dir_paths.values()}) == 4

    # 2. SHRENI_BANDHA golden cross-check (single + 2-line downward arrow bridge)
    g_shreni = golden["GOLDEN_SHRENI_LINE1_FROM_1_14"]
    shreni = ShreniBandha()
    s_coords = [[r, c] for r, c in shreni.generate_path(rows=27, cols=27, start=(1, 14), params={})]
    assert s_coords == g_shreni["expected_coords"]
    assert s_coords[-1] == g_shreni["expected_end"]
    s2 = shreni.generate_directed_steps(rows=27, cols=27, start=(1, 14), params={"line_count": 2})
    assert len(s2) == 54
    assert (s2[26]["row"], s2[26]["col"]) == (2, 13)
    assert (s2[27]["row"], s2[27]["col"]) == (3, 13)
    assert s2[27]["is_arrow_transition"] is True

    # 3. NAVAMANKA_BANDHA golden cross-check
    g_nav = golden["GOLDEN_NAVAMANKA_TOP_LEFT_BLOCK"]
    nav = NavamankaBandha()
    n_steps = nav.generate_directed_steps(rows=27, cols=27, start=(1, 1), params={})
    n_coords = [[s["row"], s["col"]] for s in n_steps]
    assert len(n_coords) == 81
    assert len({tuple(pt) for pt in n_coords}) == 81
    assert n_coords[:10] == g_nav["expected_first_10_coords"]
    assert n_steps[9]["is_arrow_transition"] is True
    assert n_coords[-1] == g_nav["expected_end"]


@pytest.mark.unit
def test_puta1_8_shloka_colour_structure_and_boundary_annotations() -> None:
    colours = get_colour_mappings()["colours"]
    assert len(colours) == 10
    bounds = get_boundary_annotations()
    assert len(bounds["puta_1_top_labels"]) == 27
    assert bounds["puta_1_top_labels"]["14"] == "1S"
    assert len(bounds["adhyaya_1_puta_shloka_index"]) == 8

    chakra = ChakraBandha()
    d_steps = chakra.generate_directed_steps(rows=27, cols=27, start=(1, 14), params={"direction": "NORTH_EAST"})
    raw_steps = [{"step": i + 1, **st} for i, st in enumerate(d_steps)]
    orig_coords = [(s["row"], s["col"]) for s in raw_steps]

    colored, groups, markers = assign_path_colors(
        path_steps=raw_steps,
        method_id="CHAKRA_BANDHA",
        rows=27,
        cols=27,
        direction="NORTH_EAST",
    )
    # Colour assignment MUST NEVER alter coordinates or order
    assert [(s["row"], s["col"]) for s in colored] == orig_coords
    assert len(groups) == 8
    assert [g["shloka_label"] for g in groups] == ["1S", "2s", "3s", "4s", "5s", "6s", "7s", "Title"]
    assert [g["cell_count"] for g in groups] == [96, 102, 99, 99, 98, 102, 101, 32]
    assert sum(g["cell_count"] for g in groups) == 729
    assert len(markers) >= 30


@pytest.mark.unit
def test_verified_chakra_1_p39_729_numerical_cells_and_all_7_shlokas() -> None:
    """Validate all 729 numerical cells of printed p.39 (1–64 domain + compound (20,5)='54-1')
    and prove CHAKRA_BANDHA (1,14) reproduces all 7 Adhyaya 1 ślokas + Title Colophon verbatim."""
    spec = get_chakra_1_numerical_p39()
    assert spec["dimensions"]["rows"] == 27
    assert spec["dimensions"]["columns"] == 27
    assert spec["total_cells"] == 729
    assert spec["immutable"] is True
    cells = spec["cells"]
    assert len(cells) == 729

    grid: dict[tuple[int, int], dict] = {}
    for item in cells:
        coord = (int(item["row"]), int(item["col"]))
        assert 1 <= coord[0] <= 27 and 1 <= coord[1] <= 27
        nums = item["numeric_values"]
        assert isinstance(nums, list) and len(nums) >= 1
        for n in nums:
            assert isinstance(n, int) and 1 <= n <= 64, f"Out-of-domain number {n} at {coord}"
        grid[coord] = item
    assert len(grid) == 729
    # Verify compound cell (20,5) = "54-1"
    assert grid[(20, 5)]["raw_literal"] == "54-1"
    assert grid[(20, 5)]["numeric_values"] == [54, 1]

    # Traverse CHAKRA_BANDHA from (1,14) and compose all 729 cells + verify every single Shloka!
    chakra = ChakraBandha()
    d_steps = chakra.generate_directed_steps(rows=27, cols=27, start=(1, 14), params={"direction": "NORTH_EAST"})
    path_steps = []
    for idx, st in enumerate(d_steps, start=1):
        coord = (st["row"], st["col"])
        item = grid[coord]
        nums = item["numeric_values"]
        tokens = [REFERENCE_BY_NUMBER[n].kannada for n in nums]
        path_steps.append(
            {
                "step": idx,
                "row": coord[0],
                "col": coord[1],
                "value": item["raw_literal"],
                "decoded_character": "".join(tokens),
                "decoded_tokens": tokens if len(tokens) > 1 else None,
                "phonetic_unit": "+".join(REFERENCE_BY_NUMBER[n].transliteration for n in nums),
                "mapping_id": "+".join(f"m-{n}" for n in nums),
            }
        )

    full_text, full_trace = compose_kannada_aksharas_with_trace(path_steps)
    assert validate_kannada_unicode(full_text)["is_valid"] is True
    assert validate_kannada_unicode(full_text)["nfc_normalized"] is True
    assert "[?" not in full_text
    assert "ಌ" not in full_text and "ೡ" not in full_text
    assert len(full_trace) > 250

    golden_shlokas = get_golden_paths()["golden_adhyaya1_puta1_shlokas"]
    assert len(golden_shlokas) == 8
    for gsh in golden_shlokas:
        s_start, s_end = gsh["step_range"]
        seg_text, _ = compose_kannada_aksharas_with_trace(path_steps[s_start - 1 : s_end])
        assert seg_text == gsh["expected_decoded_kannada"], f"Mismatch on {gsh['shloka_label']}"
        assert validate_kannada_unicode(seg_text)["is_valid"] is True


@pytest.mark.unit
def test_user_facing_frontend_uses_chakra_terminology() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    ui_files = [
        repo_root / "frontend" / "src" / "app" / "page.tsx",
        repo_root / "frontend" / "src" / "app" / "layout.tsx",
        repo_root / "frontend" / "src" / "components" / "AppShell.tsx",
        repo_root / "frontend" / "src" / "components" / "DigitalMatrixGrid.tsx",
    ]
    for path in ui_files:
        if path.exists():
            content = path.read_text(encoding="utf-8")
            assert "Cakra" not in content, f"Incorrect spelling 'Cakra' found in user-facing UI file {path}"
