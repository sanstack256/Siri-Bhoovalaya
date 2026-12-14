"""Semantic Intelligence across verified decoded ślokas using existing FalkorDB GraphRAG + historical corpus.

Strict epistemic rule:
  Semantic similarity is a discovery signal, NOT proof of identity.
  Every semantic link must carry supporting historical evidence IDs; links lacking
  explicit historical evidence are labeled CANDIDATE.
"""

from __future__ import annotations

import re
from typing import Any

from siri_bhoovalaya.intelligence.scoring.metrics import cosine_vector_similarity, jaccard_similarity

# Curated thematic concept clusters derived strictly from attested Jain philosophical / literary terms
_CONCEPT_NORMALIZATION_RULES: list[tuple[str, str, list[str]]] = [
    ("concept:bhoovalaya_citrakavya", "Bhoovalaya & Citrakāvya Composition", ["ಭೂವಲಯ", "ಭುವಲಯ", "ಕಾವ್ಯ", "ಚಕ್ರ", "ಬಂಧ", "ಟವಣೆ"]),
    ("concept:jain_jina_tirthankara", "Jina / Tīrthaṅkara & Miraculous Majesty", ["ಜಿನ", "ಮಹಾವೀರ", "ಪ್ರಾತಿಹಾರ್ಯ", "ಅತಿಶಯ", "ಮಹಿಮಾ", "ವೈಭವ"]),
    ("concept:jain_ontology_guna_paryaya", "Jain Ontology (Aṣṭa-guṇa, Paryāya & Siddhānta)", ["ಗುಣ", "ಪರ್ಯಾಯ", "ಸಿದ್ಧಾಂತ", "ಸಿದ್ಧ", "ಸೃಷ್ಟಿ", "ಅಷ್ಟ"]),
    ("concept:digambara_ascetic_discipline", "Digambara Ascetic Emblems & Mahāvrata", ["ಪಿಂಛ", "ಕಮಂಡಲ", "ಪುಸ್ತಕ", "ಪಾತ್ರೆ", "ಮಹಾವ್ರತ", "ನವಕಾರ", "ಮಂತ್ರ"]),
    ("concept:mangala_pahuda_auspicious", "Maṅgala Pāhuḍa (Auspicious Doctrinal Treatise)", ["ಮಂಗಳ", "ಪಾಹುಡ", "ಪ್ರಾಭೃತ", "ಸಿರಿ", "ಓಂಕಾರ", "ವಾಣಿ"]),
    ("concept:numerical_combinatorics", "Numerical Grid Encoding & Zero/Parity Arithmetic", ["ಅಂಕ", "ಅಕ್ಷರ", "ಸೊನ್ನೆ", "ಸಮ", "ಬೆಸ", "ಭಾಗಿಸು", "ದ್ವಿಸಂಯೋಗ", "ಕಾಲ್ನೂರು"]),
    ("concept:saptabhangi_seven_lotuses", "Sapta-bhaṅgī (Sevenfold Modes) & Lotus Imagery", ["ಭಂಗ", "ಏಳು", "ಕಮಲ", "ಗಂಧ", "ಆಗಮ", "ಕ್ರಮ"]),
]


def extract_shloka_concepts(
    *,
    word_meanings: list[dict[str, Any]],
    philosophical_terms: list[dict[str, Any]],
    sources_and_evidence: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Extract evidence-backed philosophical & literary concepts for a verified śloka."""
    attested_norms = {
        str(w.get("normalized_form") or w.get("original_word") or "")
        for w in word_meanings
        if w.get("evidence_status") != "UNRESOLVED_NO_HISTORICAL_ATTESTATION"
    }
    attested_lemmas = {
        str(w.get("candidate_lemma") or w.get("lemma") or "")
        for w in word_meanings
        if w.get("evidence_status") != "UNRESOLVED_NO_HISTORICAL_ATTESTATION"
    }
    combined = attested_norms | attested_lemmas

    concepts: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    # 1. Explicit philosophical terms attested in FalkorDB commentary & primary witnesses
    for pt in philosophical_terms:
        raw_term = str(pt.get("term") or "").strip()
        if not raw_term:
            continue
        slug = re.sub(r"[^a-z0-9]+", "_", raw_term.lower()).strip("_")[:48]
        cid = f"concept:term:{slug}" if slug else f"concept:term:{abs(hash(raw_term)) % 100000}"
        if cid not in seen_ids:
            seen_ids.add(cid)
            concepts.append(
                {
                    "concept_id": cid,
                    "name": raw_term,
                    "tradition": pt.get("tradition") or "Jain Philosophical / Literary Tradition",
                    "description": pt.get("explanation") or "",
                    "source_reference": pt.get("source_reference") or "",
                    "trigger_words": [raw_term],
                    "concept_kind": "ATTESTED_PHILOSOPHICAL_TERM",
                }
            )

    # 2. Thematic cross-śloka concept clusters backed by at least 1 attested lexical match
    ev_titles = sorted({str(e.get("source_title")) for e in sources_and_evidence if e.get("source_title")})
    for cid, label, triggers in _CONCEPT_NORMALIZATION_RULES:
        matched_trigs = [t for t in triggers if any(t in tok for tok in combined)]
        if matched_trigs and cid not in seen_ids:
            seen_ids.add(cid)
            concepts.append(
                {
                    "concept_id": cid,
                    "name": label,
                    "tradition": "Siri Bhoovalaya / Jain Literary-Philosophical Domain",
                    "description": f"Thematic concept supported by attested historical terms: {', '.join(matched_trigs)}.",
                    "source_reference": "; ".join(ev_titles[:3]) or "FalkorDB Historical Corpus",
                    "trigger_words": matched_trigs,
                    "concept_kind": "THEMATIC_CONCEPT_CLUSTER",
                }
            )

    return concepts


def compute_semantic_pair_similarity(
    *,
    concepts_a: list[dict[str, Any]],
    concepts_b: list[dict[str, Any]],
    embedding_a: list[float],
    embedding_b: list[float],
    sources_a: set[str],
    sources_b: set[str],
) -> dict[str, Any]:
    """Compute separated semantic similarity (concept overlap + embedding cosine) and historical evidence similarity."""
    cids_a = {c["concept_id"] for c in concepts_a}
    cids_b = {c["concept_id"] for c in concepts_b}
    concept_map = {c["concept_id"]: c for c in (concepts_a + concepts_b)}
    shared_cids = sorted(cids_a & cids_b)

    concept_jaccard = jaccard_similarity(cids_a, cids_b)
    embed_cos = cosine_vector_similarity(embedding_a, embedding_b)
    # Blend vector semantic similarity with grounded concept overlap (both in [0, 1])
    semantic_score = round(0.55 * concept_jaccard + 0.45 * embed_cos, 4) if (cids_a or cids_b) else embed_cos

    shared_sources = sorted(sources_a & sources_b)
    historical_score = jaccard_similarity(sources_a, sources_b)

    return {
        "semantic_score": semantic_score,
        "concept_jaccard": concept_jaccard,
        "embedding_cosine": embed_cos,
        "historical_score": historical_score,
        "shared_concepts": [
            {
                "concept_id": cid,
                "name": concept_map[cid]["name"],
                "source_reference": concept_map[cid].get("source_reference"),
            }
            for cid in shared_cids
        ],
        "shared_sources": shared_sources,
    }
