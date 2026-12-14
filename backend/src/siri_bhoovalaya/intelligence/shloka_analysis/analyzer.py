"""Cross-Shloka Intelligence Engine — compares all verified decoded ślokas across all ingested Putas.

Produces six strictly independent similarity dimensions for every śloka pair:
  numerical, phonetic, lexical, grammatical, semantic, historical
plus exact/near-duplicate detection, shared words, shared lemmas, shared concepts,
verifiable evidence IDs, and clear human-readable explanations.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from siri_bhoovalaya.intelligence import INTELLIGENCE_ALGORITHM_VERSION
from siri_bhoovalaya.intelligence.provenance.tracker import make_discovery_id
from siri_bhoovalaya.intelligence.scoring.metrics import (
    compute_weighted_rank,
    jaccard_similarity,
    longest_common_contiguous_subsequences,
    ngram_dice_similarity,
    normalized_lcs_ratio,
)
from siri_bhoovalaya.intelligence.semantic_analysis.analyzer import compute_semantic_pair_similarity


@dataclass
class VerifiedShlokaRecord:
    """Complete source-verified representation of a decoded Siri Bhoovalaya śloka."""

    shloka_id: str
    label: str
    title: str
    puta_id: str
    chakra_id: str
    matrix_version_id: str
    bandha_id: str
    traversal_path_id: str
    color_hex: str | None
    step_start: int
    step_end: int
    coords: list[tuple[int, int]]
    numeric_sequence: list[int]
    mula_varna_sequence: list[str]
    normalized_phonetic_tokens: list[str]
    syllables: list[str]
    cv_pattern: str
    decoded_kannada: str
    published_witness_kannada: str | None
    transliteration: str | None
    english_meaning: str | None
    historical_context: str | None
    languages: list[str]
    word_meanings: list[dict[str, Any]]
    morphological_profile: dict[str, Any]
    concepts: list[dict[str, Any]]
    sources_and_evidence: list[dict[str, Any]]
    alternative_interpretations: list[dict[str, Any]]
    embedding: list[float] = field(default_factory=list)
    verification_status: str = "SOURCE_VERIFIED"


def compare_shloka_pair(
    a: VerifiedShlokaRecord,
    b: VerifiedShlokaRecord,
    *,
    source_content_hash: str,
    weighting_profile: str = "shloka_balanced_v1",
) -> dict[str, Any]:
    """Compute all 6 separated similarity dimensions and traceable evidence between two verified ślokas."""
    # 1. Numerical similarity (1–64 sequence 3-gram Dice + non-contiguous LCS)
    if a.numeric_sequence == b.numeric_sequence and a.numeric_sequence:
        numerical_sim = 1.0
    else:
        num_3 = ngram_dice_similarity(a.numeric_sequence, b.numeric_sequence, n=3)
        num_lcs = normalized_lcs_ratio(a.numeric_sequence, b.numeric_sequence, max_window=140)
        numerical_sim = round(0.55 * num_3 + 0.45 * num_lcs, 4)

    shared_num_subseqs = longest_common_contiguous_subsequences(
        a.numeric_sequence, b.numeric_sequence, min_len=3, max_results=6
    )

    # 2. Phonetic similarity (normalized 64 Mūla Varṇa phonetic tokens + syllabic rhythm)
    if a.normalized_phonetic_tokens == b.normalized_phonetic_tokens and a.normalized_phonetic_tokens:
        phonetic_sim = 1.0
    else:
        ph_3 = ngram_dice_similarity(a.normalized_phonetic_tokens, b.normalized_phonetic_tokens, n=3)
        syl_2 = ngram_dice_similarity(a.syllables, b.syllables, n=2)
        phonetic_sim = round(0.60 * ph_3 + 0.40 * syl_2, 4)

    shared_phon_subseqs = longest_common_contiguous_subsequences(
        a.normalized_phonetic_tokens, b.normalized_phonetic_tokens, min_len=3, max_results=6
    )

    # 3. Lexical similarity (attested normalized Kannada words & historical lemmas)
    attested_a = [w for w in a.word_meanings if w.get("evidence_status") != "UNRESOLVED_NO_HISTORICAL_ATTESTATION"]
    attested_b = [w for w in b.word_meanings if w.get("evidence_status") != "UNRESOLVED_NO_HISTORICAL_ATTESTATION"]

    words_a = {str(w.get("normalized_form") or w.get("original_word") or "") for w in attested_a if w.get("original_word")}
    words_b = {str(w.get("normalized_form") or w.get("original_word") or "") for w in attested_b if w.get("original_word")}
    lemmas_a = {str(w.get("candidate_lemma") or w.get("lemma") or "") for w in attested_a if (w.get("candidate_lemma") or w.get("lemma"))}
    lemmas_b = {str(w.get("candidate_lemma") or w.get("lemma") or "") for w in attested_b if (w.get("candidate_lemma") or w.get("lemma"))}

    shared_words = sorted(words_a & words_b)
    shared_lemmas = sorted(lemmas_a & lemmas_b)
    word_jacc = jaccard_similarity(words_a, words_b)
    lemma_jacc = jaccard_similarity(lemmas_a, lemmas_b)
    lexical_sim = round(0.45 * word_jacc + 0.55 * lemma_jacc, 4)

    # 4. Grammatical similarity (Old Kannada case/verb suffix markers + POS bigram structure)
    suf_a = set(a.morphological_profile.get("suffix_markers") or [])
    suf_b = set(b.morphological_profile.get("suffix_markers") or [])
    pos_a = list(a.morphological_profile.get("pos_sequence") or [])
    pos_b = list(b.morphological_profile.get("pos_sequence") or [])
    suf_jacc = jaccard_similarity(suf_a, suf_b)
    pos_dice = ngram_dice_similarity(pos_a, pos_b, n=2)
    grammatical_sim = round(0.50 * suf_jacc + 0.50 * pos_dice, 4)

    # 5 & 6. Semantic similarity & Historical evidence similarity
    srcs_a = {str(e.get("source_id") or e.get("citation_id")) for e in a.sources_and_evidence if (e.get("source_id") or e.get("citation_id"))}
    srcs_b = {str(e.get("source_id") or e.get("citation_id")) for e in b.sources_and_evidence if (e.get("source_id") or e.get("citation_id"))}
    sem_res = compute_semantic_pair_similarity(
        concepts_a=a.concepts,
        concepts_b=b.concepts,
        embedding_a=a.embedding,
        embedding_b=b.embedding,
        sources_a=srcs_a,
        sources_b=srcs_b,
    )
    semantic_sim = sem_res["semantic_score"]
    historical_sim = sem_res["historical_score"]

    similarity = {
        "numerical": numerical_sim,
        "phonetic": phonetic_sim,
        "lexical": lexical_sim,
        "grammatical": grammatical_sim,
        "semantic": semantic_sim,
        "historical": historical_sim,
    }
    composite = compute_weighted_rank(similarity, weighting_profile)

    # Classify relationship type cleanly
    if a.decoded_kannada == b.decoded_kannada:
        match_category = "EXACT_REPEATED_SHLOKA"
        rel_type = "NUMERICALLY_SIMILAR_TO"
    elif numerical_sim >= 0.75 or lexical_sim >= 0.65:
        match_category = "NEAR_DUPLICATE_SHLOKA"
        rel_type = "SHARES_WORD_WITH"
    elif len(shared_words) >= 1 or len(shared_lemmas) >= 1:
        match_category = "SHARED_LEXICAL_AND_THEMATIC"
        rel_type = "SHARES_WORD_WITH"
    elif semantic_sim >= 0.35 and len(sem_res["shared_concepts"]) >= 1:
        match_category = "SEMANTIC_CONCEPT_RELATED"
        rel_type = "SEMANTICALLY_RELATED_TO"
    elif phonetic_sim >= 0.30:
        match_category = "PHONETICALLY_RELATED"
        rel_type = "PHONETICALLY_SIMILAR_TO"
    else:
        match_category = "LOW_OVERLAP_PAIR"
        rel_type = "SEMANTICALLY_RELATED_TO"

    evidence_ids = sorted(
        {
            str(e.get("citation_id"))
            for e in (a.sources_and_evidence + b.sources_and_evidence)
            if e.get("citation_id")
        }
    )[:12]

    parts_exp: list[str] = [f"{a.title} vs {b.title} ({match_category.replace('_', ' ').lower()})"]
    if shared_words:
        parts_exp.append(f"shared Kannada words: {', '.join(shared_words[:6])}")
    if shared_lemmas:
        parts_exp.append(f"shared historical lemmas: {', '.join(shared_lemmas[:6])}")
    if sem_res["shared_concepts"]:
        parts_exp.append(
            f"shared concepts: {', '.join(c['name'] for c in sem_res['shared_concepts'][:4])}"
        )
    if shared_num_subseqs:
        parts_exp.append(
            f"matching numerical 1–64 subsequence(s) up to length {shared_num_subseqs[0]['length']}"
        )
    parts_exp.append(
        f"scores [num={numerical_sim:.2f}, phon={phonetic_sim:.2f}, lex={lexical_sim:.2f}, "
        f"gram={grammatical_sim:.2f}, sem={semantic_sim:.2f}, hist={historical_sim:.2f}]"
    )

    disc_id = make_discovery_id("SHLOKA_SIMILARITY", a.shloka_id, b.shloka_id, rel_type)
    return {
        "discovery_id": disc_id,
        "discovery_type": "SHLOKA_SIMILARITY",
        "relationship_type": rel_type,
        "match_category": match_category,
        "is_cross_puta": a.puta_id != b.puta_id,
        "shloka_a": a.shloka_id,
        "shloka_a_label": a.label,
        "shloka_a_title": a.title,
        "shloka_b": b.shloka_id,
        "shloka_b_label": b.label,
        "shloka_b_title": b.title,
        "puta_ids": sorted({a.puta_id, b.puta_id}),
        "chakra_ids": sorted({a.chakra_id, b.chakra_id}),
        "bandha_ids": sorted({a.bandha_id, b.bandha_id}),
        "languages": sorted(set(a.languages) | set(b.languages)),
        "similarity": similarity,
        "composite_rank_score": composite,
        "weighting_profile": weighting_profile,
        "shared_words": shared_words,
        "shared_lemmas": shared_lemmas,
        "shared_concepts": sem_res["shared_concepts"],
        "shared_grammatical_markers": sorted(suf_a & suf_b),
        "matching_numerical_subsequences": shared_num_subseqs[:4],
        "matching_phonetic_subsequences": shared_phon_subseqs[:4],
        "evidence_ids": evidence_ids,
        "explanation": "; ".join(parts_exp) + ".",
        "discovery_method": "DETERMINISTIC_MULTI_DIMENSIONAL_SHLOKA_COMPARISON",
        "algorithm_version": INTELLIGENCE_ALGORITHM_VERSION,
        "source_content_hash": source_content_hash,
        "verification_status": "CANDIDATE",
    }
