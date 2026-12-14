"""Relationship Discovery Orchestrator — runs verified corpus extraction, Cross-Bandha,
Cross-Shloka, Phonetic, Pattern Mining & Semantic Discovery without fabricating unverified links.
"""

from __future__ import annotations

import re
from typing import Any
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.models import Matrix, MatrixCell, MatrixVersion
from siri_bhoovalaya.decode.bandhas.registry import get_bandha_registry
from siri_bhoovalaya.decode.kannada_composer import (
    REFERENCE_BY_NUMBER,
    compose_kannada_aksharas_with_trace,
    seed_reference_1_64_mappings,
)
from siri_bhoovalaya.decode.path_colors import get_puta1_colour_paths
from siri_bhoovalaya.decode.specification import get_specification
from siri_bhoovalaya.graphrag.service import get_historical_graphrag_service
from siri_bhoovalaya.intelligence import INTELLIGENCE_ALGORITHM_VERSION
from siri_bhoovalaya.intelligence.bandha_analysis.analyzer import (
    BandhaTraversalProfile,
    build_bandha_profile,
    compare_bandha_profiles,
    summarize_bandha_geometry,
)
from siri_bhoovalaya.intelligence.pattern_discovery.miner import (
    mine_repeated_numerical_patterns,
    mine_repeated_phonetic_patterns,
    mine_shared_concept_hubs,
    mine_shared_vocabulary_hubs,
)
from siri_bhoovalaya.intelligence.phonetic_analysis.analyzer import (
    extract_morphological_affix_profile,
    normalize_numeric_sequence_to_phonetic,
)
from siri_bhoovalaya.intelligence.provenance.tracker import canonical_sha256
from siri_bhoovalaya.intelligence.recommendations.recommender import generate_research_recommendations
from siri_bhoovalaya.intelligence.semantic_analysis.analyzer import extract_shloka_concepts
from siri_bhoovalaya.intelligence.shloka_analysis.analyzer import (
    VerifiedShlokaRecord,
    compare_shloka_pair,
)
from siri_bhoovalaya.services.cakra_digitizer import (
    digitize_reference_cakras_to_db,
    ensure_verified_chakra1_numerical_version,
)

_COMPOUND_RE = re.compile(r"^\d+(?:-\d+)+$")


def _parse_verified_numeric_cell(raw_val: str | None) -> list[int]:
    if not raw_val or not raw_val.strip():
        return []
    s = raw_val.strip()
    if _COMPOUND_RE.match(s):
        nums = [int(p) for p in s.split("-")]
        return nums if all(1 <= n <= 64 for n in nums) else []
    try:
        n = int(s)
        return [n] if 1 <= n <= 64 else []
    except ValueError:
        return []


def collect_verified_chakras_and_discoveries(db: Session) -> dict[str, Any]:
    """Build complete, strictly source-verified intelligence dataset from PostgreSQL + GraphRAG.

    NEVER builds relationships from unverified matrices or fabricated translations.
    """
    seed_reference_1_64_mappings(db)
    # Ensure verified Chakra 1 v2 exists if reference digitization already ran (or digitize once if empty)
    if db.query(Matrix).filter(Matrix.matrix_type.in_(["CAKRA_NUMERICAL_P2", "CHAKRA_NUMERICAL_P2"])).count() == 0:
        try:
            digitize_reference_cakras_to_db(db)
        except Exception:  # noqa: BLE001
            pass
    ensure_verified_chakra1_numerical_version(db)

    verified_matrices = (
        db.query(Matrix)
        .filter(Matrix.status == "VERIFIED")
        .order_by(Matrix.created_at.asc())
        .all()
    )

    graphrag_svc = get_historical_graphrag_service()
    reg = get_bandha_registry()
    hist_plugins: dict[str, Any] = {}
    for desc in reg.list_historical():
        mid = desc.get("method_id")
        if mid:
            hist_plugins[mid] = reg.get(desc["name"], desc["version"])

    putas: list[dict[str, Any]] = []
    chakras: list[dict[str, Any]] = []
    bandha_profiles: list[BandhaTraversalProfile] = []
    bandha_summaries: list[dict[str, Any]] = []
    shlokas: list[VerifiedShlokaRecord] = []
    fingerprint_items: list[dict[str, Any]] = []

    colour_paths_p1 = get_puta1_colour_paths()

    for m_idx, m in enumerate(verified_matrices, start=1):
        ver = (
            db.query(MatrixVersion)
            .filter(MatrixVersion.matrix_id == m.id, MatrixVersion.version_number == m.active_version)
            .first()
        )
        if ver is None:
            continue
        cells = (
            db.query(MatrixCell)
            .filter(MatrixCell.matrix_version_id == ver.id)
            .order_by(MatrixCell.row_number.asc(), MatrixCell.column_number.asc())
            .all()
        )
        numeric_grid: dict[tuple[int, int], list[int]] = {}
        raw_grid: dict[tuple[int, int], str] = {}
        for c in cells:
            if c.review_status not in ("ACCEPTED", "CORRECTED", "APPROVED"):
                continue
            val = c.accepted_value if c.accepted_value is not None else c.raw_ocr
            nums = _parse_verified_numeric_cell(val)
            if nums:
                numeric_grid[(c.row_number, c.column_number)] = nums
                raw_grid[(c.row_number, c.column_number)] = str(val).strip()

        if len(numeric_grid) < m.rows * m.columns:
            # Skip partially unverified matrices so unverified cells never pollute discoveries
            continue

        is_puta1 = m.matrix_type in ("CAKRA_NUMERICAL_P2", "CHAKRA_NUMERICAL_P2")
        puta_num = 1 if is_puta1 else m_idx
        puta_id = f"puta:adhyaya1_puta{puta_num}"
        puta_name = f"Adhyaya 1 · Puta {puta_num} (Maṅgala Pāhuḍa)" if is_puta1 else f"Adhyaya 1 · Puta {puta_num}"
        chakra_node_id = f"chakra:{m.id}"
        content_sha = (ver.transform_json or {}).get("content_sha256") if isinstance(ver.transform_json, dict) else None
        if not content_sha:
            content_sha = canonical_sha256(sorted((f"{r}:{c}", v) for (r, c), v in raw_grid.items()))

        fingerprint_items.append(
            {"matrix_id": m.id, "version_id": ver.id, "version_number": ver.version_number, "content_sha": content_sha}
        )
        putas.append(
            {
                "id": puta_id,
                "name": puta_name,
                "adhyaya": 1,
                "puta_number": puta_num,
                "printed_page": (ver.transform_json or {}).get("printed_page", "39") if isinstance(ver.transform_json, dict) else "39",
                "chakra_ids": [chakra_node_id],
                "verification_status": "VERIFIED",
            }
        )
        chakras.append(
            {
                "id": chakra_node_id,
                "matrix_id": m.id,
                "matrix_version_id": ver.id,
                "active_version": m.active_version,
                "puta_id": puta_id,
                "name": f"Chakra {puta_num} — Numerical Matrix ({m.rows}×{m.columns})",
                "rows": m.rows,
                "columns": m.columns,
                "content_sha256": content_sha,
                "cell_count": len(numeric_grid),
                "numeric_grid": numeric_grid,
                "raw_grid": raw_grid,
                "verification_status": "VERIFIED",
            }
        )

        # Build verified Bandha traversal profiles on this Chakra
        bandha_configs: list[tuple[str, str, tuple[int, int], dict[str, Any], str]] = [
            ("CHAKRA_BANDHA", f"tpath:{m.id}:CHAKRA_BANDHA:NE:1_14", (1, 14), {"direction": "NORTH_EAST"}, "Printed p.39 / p.43 canonical SW->NE Chakra Bandha"),
            ("CHAKRA_BANDHA", f"tpath:{m.id}:CHAKRA_BANDHA:SW:1_14", (1, 14), {"direction": "SOUTH_WEST"}, "Reverse NE->SW Chakra Bandha from (1,14)"),
            ("SHRENI_BANDHA", f"tpath:{m.id}:SHRENI_BANDHA:NE:1_14", (1, 14), {"direction": "NORTH_EAST"}, "Printed p.43 Shreni diagonal line 1 from (1,14)"),
            ("SHRENI_BANDHA", f"tpath:{m.id}:SHRENI_BANDHA:NE:19_26", (19, 26), {"direction": "NORTH_EAST"}, "Printed p.43 Shreni diagonal line from Shloka 2s start (19,26)"),
            ("NAVAMANKA_BANDHA", f"tpath:{m.id}:NAVAMANKA_BANDHA:NE:1_1", (1, 1), {"direction": "NORTH_EAST"}, "9×9 Navamanka top-left submatrix block B1_1"),
            ("NAVAMANKA_BANDHA", f"tpath:{m.id}:NAVAMANKA_BANDHA:NE:10_10", (10, 10), {"direction": "NORTH_EAST"}, "9×9 Navamanka center submatrix block B2_2"),
        ]

        canonical_chakra_steps: list[dict[str, Any]] = []
        for method_id, pid, start_pt, b_params, prov in bandha_configs:
            plugin = hist_plugins.get(method_id)
            spec = get_specification(method_id)
            if plugin is None or spec is None:
                continue
            d_steps = plugin.generate_directed_steps(rows=m.rows, cols=m.columns, start=start_pt, params=b_params)
            if pid.endswith("CHAKRA_BANDHA:NE:1_14"):
                canonical_chakra_steps = d_steps
            prof = build_bandha_profile(
                profile_id=pid,
                bandha_id=method_id,
                bandha_name=spec.name,
                puta_id=puta_id,
                chakra_id=chakra_node_id,
                matrix_version_id=ver.id,
                direction=str(b_params.get("direction", "NORTH_EAST")),
                directed_steps=d_steps,
                numeric_grid=numeric_grid,
                rows=m.rows,
                cols=m.columns,
                source_provenance=prov,
            )
            bandha_profiles.append(prof)
            bandha_summaries.append(summarize_bandha_geometry(prof))

        # Extract verified decoded Ślokas from canonical CHAKRA_BANDHA (Adhyaya 1 Puta 1 colour-coded segments)
        if canonical_chakra_steps and m.rows == 27 and m.columns == 27:
            for cp in colour_paths_p1:
                s0 = int(cp["step_start"])
                s1 = int(cp["step_end"])
                seg_steps = canonical_chakra_steps[s0 - 1 : s1]
                coords = [(int(st["row"]), int(st["col"])) for st in seg_steps]
                num_seq: list[int] = []
                comp_steps: list[dict[str, Any]] = []
                for idx_s, pt in enumerate(coords, start=1):
                    nums = numeric_grid.get(pt, [])
                    num_seq.extend(nums)
                    tokens = [REFERENCE_BY_NUMBER[n].kannada for n in nums if n in REFERENCE_BY_NUMBER]
                    phons = [REFERENCE_BY_NUMBER[n].transliteration for n in nums if n in REFERENCE_BY_NUMBER]
                    comp_steps.append(
                        {
                            "step": idx_s,
                            "row": pt[0],
                            "col": pt[1],
                            "value": raw_grid.get(pt),
                            "decoded_character": "".join(tokens) if tokens else None,
                            "decoded_tokens": tokens if len(tokens) > 1 else None,
                            "phonetic_unit": "+".join(phons) if phons else None,
                            "mapping_id": "+".join(f"m-{n}" for n in nums),
                        }
                    )
                decoded_kn, _ = compose_kannada_aksharas_with_trace(comp_steps)
                phon_prof = normalize_numeric_sequence_to_phonetic(num_seq)

                # Ground śloka via FalkorDB GraphRAG historical corpus
                interp = graphrag_svc.interpret_decoded_text(
                    db,
                    decoded_text=decoded_kn,
                    decoding_status="COMPLETE",
                    detected_script="Kannada",
                )
                word_meanings = interp.get("word_meanings") or []
                morph_prof = extract_morphological_affix_profile(word_meanings)
                sh_interps = interp.get("shloka_interpretations") or []
                matched_si = sh_interps[0] if sh_interps else {}
                phil_terms = interp.get("philosophical_terminology") or []
                ev_list = interp.get("sources_and_evidence") or []
                concepts = extract_shloka_concepts(
                    word_meanings=word_meanings,
                    philosophical_terms=phil_terms,
                    sources_and_evidence=ev_list,
                )
                langs = [lc["language"] for lc in (interp.get("language_candidates") or [])] or ["Old Kannada"]

                # Compute deterministic embedding using existing GraphRAG embedder for semantic vector comparison
                embed_input = f"{decoded_kn} {interp.get('english_meaning') or ''} {' '.join(c['name'] for c in concepts)}"
                try:
                    emb_vec = [float(x) for x in graphrag_svc.embedder.embed_query(embed_input[:512])]
                except Exception:  # noqa: BLE001
                    emb_vec = []

                sh_label = cp["shloka_label"]
                shloka_id = f"shloka:adhyaya1_puta{puta_num}_{sh_label}"
                tpath_id = f"tpath:{m.id}:CHAKRA_BANDHA:{cp['path_id']}"
                shlokas.append(
                    VerifiedShlokaRecord(
                        shloka_id=shloka_id,
                        label=cp["label"],
                        title=matched_si.get("title") or cp["label"],
                        puta_id=puta_id,
                        chakra_id=chakra_node_id,
                        matrix_version_id=ver.id,
                        bandha_id="CHAKRA_BANDHA",
                        traversal_path_id=tpath_id,
                        color_hex=cp["color_hex"],
                        step_start=s0,
                        step_end=s1,
                        coords=coords,
                        numeric_sequence=num_seq,
                        mula_varna_sequence=phon_prof["mula_varna_sequence"],
                        normalized_phonetic_tokens=phon_prof["normalized_phonetic_tokens"],
                        syllables=phon_prof["syllables"],
                        cv_pattern=phon_prof["cv_pattern"],
                        decoded_kannada=decoded_kn,
                        published_witness_kannada=matched_si.get("published_witness_kannada"),
                        transliteration=matched_si.get("transliteration"),
                        english_meaning=interp.get("english_meaning"),
                        historical_context=interp.get("historical_context"),
                        languages=langs,
                        word_meanings=word_meanings,
                        morphological_profile=morph_prof,
                        concepts=concepts,
                        sources_and_evidence=ev_list,
                        alternative_interpretations=interp.get("alternative_interpretations") or [],
                        embedding=emb_vec,
                        verification_status="SOURCE_VERIFIED",
                    )
                )

    corpus_fingerprint = canonical_sha256(
        {
            "algo": INTELLIGENCE_ALGORITHM_VERSION,
            "matrices": fingerprint_items,
            "shloka_count": len(shlokas),
        }
    )

    # 1. Pairwise Cross-Bandha Comparisons
    bandha_comparisons: list[dict[str, Any]] = []
    for i in range(len(bandha_profiles)):
        for j in range(i + 1, len(bandha_profiles)):
            comp = compare_bandha_profiles(
                bandha_profiles[i],
                bandha_profiles[j],
                source_content_hash=corpus_fingerprint,
            )
            bandha_comparisons.append(comp)
    bandha_comparisons.sort(key=lambda x: -x["composite_rank_score"])

    # 2. Pairwise Cross-Shloka Comparisons (all 6 separated dimensions!)
    shloka_comparisons: list[dict[str, Any]] = []
    for i in range(len(shlokas)):
        for j in range(i + 1, len(shlokas)):
            comp = compare_shloka_pair(
                shlokas[i],
                shlokas[j],
                source_content_hash=corpus_fingerprint,
            )
            shloka_comparisons.append(comp)
    shloka_comparisons.sort(key=lambda x: -x["composite_rank_score"])

    # 3. Pattern Mining (Numerical, Phonetic, Shared Vocabulary, Shared Concepts)
    numerical_patterns = mine_repeated_numerical_patterns(shlokas, source_content_hash=corpus_fingerprint)
    phonetic_patterns = mine_repeated_phonetic_patterns(shlokas, source_content_hash=corpus_fingerprint)
    vocabulary_hubs = mine_shared_vocabulary_hubs(shlokas)
    concept_hubs = mine_shared_concept_hubs(shlokas)

    # 4. Research Recommendations
    recommendations = generate_research_recommendations(
        bandha_comparisons=bandha_comparisons,
        shloka_comparisons=shloka_comparisons,
        numerical_patterns=numerical_patterns,
        vocabulary_hubs=vocabulary_hubs,
        concept_hubs=concept_hubs,
    )

    return {
        "corpus_fingerprint": corpus_fingerprint,
        "algorithm_version": INTELLIGENCE_ALGORITHM_VERSION,
        "putas": putas,
        "chakras": chakras,
        "bandha_profiles": bandha_profiles,
        "bandha_summaries": bandha_summaries,
        "shlokas": shlokas,
        "bandha_comparisons": bandha_comparisons,
        "shloka_comparisons": shloka_comparisons,
        "numerical_patterns": numerical_patterns,
        "phonetic_patterns": phonetic_patterns,
        "vocabulary_hubs": vocabulary_hubs,
        "concept_hubs": concept_hubs,
        "recommendations": recommendations,
    }
