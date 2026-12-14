"""Deterministic Pattern Discovery Miner across verified Siri Bhoovalaya numerical, phonetic & lexical corpora.

Mines:
  1. Repeated numerical subsequences (1–64) recurring across multiple ślokas.
  2. Repeated normalized phonetic n-grams (derived strictly from 64 Mūla Varṇas).
  3. Shared historical vocabulary & lemma hubs across multiple ślokas / Putas.
  4. Shared Jain philosophical & literary concept hubs across multiple ślokas.
"""

from __future__ import annotations

from typing import Any

from siri_bhoovalaya.decode.kannada_composer import REFERENCE_BY_NUMBER
from siri_bhoovalaya.intelligence import INTELLIGENCE_ALGORITHM_VERSION
from siri_bhoovalaya.intelligence.provenance.tracker import canonical_sha256
from siri_bhoovalaya.intelligence.shloka_analysis.analyzer import VerifiedShlokaRecord


def mine_repeated_numerical_patterns(
    shlokas: list[VerifiedShlokaRecord],
    *,
    source_content_hash: str,
    min_len: int = 4,
    max_len: int = 7,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Find exact contiguous numerical (1–64) subsequences occurring across >= 2 verified ślokas."""
    occ: dict[tuple[int, ...], dict[str, list[int]]] = {}
    for sh in shlokas:
        seq = sh.numeric_sequence
        for length in range(min_len, max_len + 1):
            for i in range(max(0, len(seq) - length + 1)):
                gram = tuple(seq[i : i + length])
                occ.setdefault(gram, {}).setdefault(sh.shloka_id, []).append(i + 1)

    sh_map = {s.shloka_id: s for s in shlokas}
    candidates = [
        (gram, sh_hits)
        for gram, sh_hits in occ.items()
        if len(sh_hits) >= 2
    ]
    # Sort longest first, then most ślokas covered, then deterministic lexicographic order
    candidates.sort(key=lambda kv: (-len(kv[0]), -len(kv[1]), kv[0]))

    # Prune strict sub-grams that appear in the exact same śloka set as a longer retained pattern
    kept: list[tuple[tuple[int, ...], dict[str, list[int]]]] = []
    for gram, sh_hits in candidates:
        s_str = ",".join(map(str, gram))
        sh_set = set(sh_hits.keys())
        redundant = False
        for k_gram, k_hits in kept:
            if len(k_gram) > len(gram) and sh_set.issubset(set(k_hits.keys())):
                if s_str in ",".join(map(str, k_gram)):
                    redundant = True
                    break
        if not redundant:
            kept.append((gram, sh_hits))
            if len(kept) >= limit:
                break

    results: list[dict[str, Any]] = []
    for gram, sh_hits in kept:
        mula = [REFERENCE_BY_NUMBER[n].kannada if n in REFERENCE_BY_NUMBER else "?" for n in gram]
        phon = [REFERENCE_BY_NUMBER[n].transliteration if n in REFERENCE_BY_NUMBER else "?" for n in gram]
        sh_ids = sorted(sh_hits.keys())
        puta_ids = sorted({sh_map[sid].puta_id for sid in sh_ids})
        chakra_ids = sorted({sh_map[sid].chakra_id for sid in sh_ids})
        pat_id = f"pat:num:{canonical_sha256(list(gram))[:16]}"
        results.append(
            {
                "pattern_id": pat_id,
                "discovery_type": "REPEATED_NUMERICAL_PATTERN",
                "numeric_subsequence": list(gram),
                "length": len(gram),
                "mula_varna_sequence": mula,
                "phonetic_sequence": phon,
                "shloka_count": len(sh_ids),
                "total_occurrences": sum(len(v) for v in sh_hits.values()),
                "shloka_ids": sh_ids,
                "shloka_labels": [sh_map[sid].label for sid in sh_ids],
                "occurrences_by_shloka": sh_hits,
                "puta_ids": puta_ids,
                "chakra_ids": chakra_ids,
                "explanation": (
                    f"Numerical subsequence {list(gram)} ({''.join(mula)} / {'-'.join(phon)}) recurs across "
                    f"{len(sh_ids)} verified ślokas: {', '.join(sh_map[sid].label for sid in sh_ids)}."
                ),
                "algorithm_version": INTELLIGENCE_ALGORITHM_VERSION,
                "source_content_hash": source_content_hash,
            }
        )
    return results


def mine_repeated_phonetic_patterns(
    shlokas: list[VerifiedShlokaRecord],
    *,
    source_content_hash: str,
    min_len: int = 4,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Find repeated normalized phonetic n-grams (64 Mūla Varṇa phonetic layer) across >= 2 verified ślokas."""
    occ: dict[tuple[str, ...], dict[str, list[int]]] = {}
    for sh in shlokas:
        toks = sh.normalized_phonetic_tokens
        for length in (min_len + 2, min_len + 1, min_len):
            for i in range(max(0, len(toks) - length + 1)):
                gram = tuple(toks[i : i + length])
                if "?" in gram:
                    continue
                occ.setdefault(gram, {}).setdefault(sh.shloka_id, []).append(i + 1)

    sh_map = {s.shloka_id: s for s in shlokas}
    candidates = [(g, h) for g, h in occ.items() if len(h) >= 2]
    candidates.sort(key=lambda kv: (-len(kv[0]), -len(kv[1]), kv[0]))

    kept: list[tuple[tuple[str, ...], dict[str, list[int]]]] = []
    for gram, hits in candidates:
        g_str = "-".join(gram)
        h_set = set(hits.keys())
        if any(len(kg) > len(gram) and h_set.issubset(set(kh.keys())) and g_str in "-".join(kg) for kg, kh in kept):
            continue
        kept.append((gram, hits))
        if len(kept) >= limit:
            break

    return [
        {
            "pattern_id": f"pat:phon:{canonical_sha256(list(gram))[:16]}",
            "discovery_type": "REPEATED_PHONETIC_PATTERN",
            "phonetic_ngram": list(gram),
            "phonetic_string": "-".join(gram),
            "length": len(gram),
            "shloka_count": len(hits),
            "total_occurrences": sum(len(v) for v in hits.values()),
            "shloka_ids": sorted(hits.keys()),
            "shloka_labels": [sh_map[sid].label for sid in sorted(hits.keys())],
            "puta_ids": sorted({sh_map[sid].puta_id for sid in hits}),
            "explanation": (
                f"Normalized phonetic motif /{'-'.join(gram)}/ recurs across {len(hits)} verified ślokas "
                f"({', '.join(sh_map[sid].label for sid in sorted(hits.keys()))})."
            ),
            "algorithm_version": INTELLIGENCE_ALGORITHM_VERSION,
            "source_content_hash": source_content_hash,
        }
        for gram, hits in kept
    ]


def mine_shared_vocabulary_hubs(shlokas: list[VerifiedShlokaRecord]) -> list[dict[str, Any]]:
    """Aggregate attested historical words & lemmas shared across >= 2 verified ślokas."""
    by_lemma: dict[str, dict[str, Any]] = {}
    for sh in shlokas:
        for w in sh.word_meanings:
            if w.get("evidence_status") == "UNRESOLVED_NO_HISTORICAL_ATTESTATION":
                continue
            lemma = str(w.get("candidate_lemma") or w.get("lemma") or w.get("normalized_form") or "").strip()
            if not lemma:
                continue
            rec = by_lemma.setdefault(
                lemma,
                {
                    "lemma": lemma,
                    "normalized_forms": set(),
                    "surface_forms": set(),
                    "language": w.get("language") or "Old Kannada",
                    "transliteration": w.get("transliteration"),
                    "historical_meaning": w.get("historical_meaning"),
                    "supporting_source": w.get("supporting_source"),
                    "shloka_ids": set(),
                    "shloka_labels": set(),
                    "puta_ids": set(),
                },
            )
            if w.get("normalized_form"):
                rec["normalized_forms"].add(str(w["normalized_form"]))
            if w.get("original_form") or w.get("original_word"):
                rec["surface_forms"].add(str(w.get("original_form") or w.get("original_word")))
            rec["shloka_ids"].add(sh.shloka_id)
            rec["shloka_labels"].add(sh.label)
            rec["puta_ids"].add(sh.puta_id)

    hubs = []
    for lemma, rec in by_lemma.items():
        if len(rec["shloka_ids"]) >= 2:
            hubs.append(
                {
                    "lemma": lemma,
                    "normalized_forms": sorted(rec["normalized_forms"]),
                    "surface_forms": sorted(rec["surface_forms"]),
                    "language": rec["language"],
                    "transliteration": rec["transliteration"],
                    "historical_meaning": rec["historical_meaning"],
                    "supporting_source": rec["supporting_source"],
                    "shloka_count": len(rec["shloka_ids"]),
                    "shloka_ids": sorted(rec["shloka_ids"]),
                    "shloka_labels": sorted(rec["shloka_labels"]),
                    "puta_ids": sorted(rec["puta_ids"]),
                }
            )
    hubs.sort(key=lambda h: (-h["shloka_count"], h["lemma"]))
    return hubs


def mine_shared_concept_hubs(shlokas: list[VerifiedShlokaRecord]) -> list[dict[str, Any]]:
    """Aggregate philosophical & literary concepts appearing across >= 2 verified ślokas."""
    by_cid: dict[str, dict[str, Any]] = {}
    for sh in shlokas:
        for c in sh.concepts:
            cid = c["concept_id"]
            rec = by_cid.setdefault(
                cid,
                {
                    "concept_id": cid,
                    "name": c["name"],
                    "tradition": c.get("tradition"),
                    "description": c.get("description"),
                    "source_reference": c.get("source_reference"),
                    "shloka_ids": set(),
                    "shloka_labels": set(),
                    "puta_ids": set(),
                    "trigger_words": set(),
                },
            )
            rec["shloka_ids"].add(sh.shloka_id)
            rec["shloka_labels"].add(sh.label)
            rec["puta_ids"].add(sh.puta_id)
            for tw in c.get("trigger_words") or []:
                rec["trigger_words"].add(str(tw))

    hubs = []
    for cid, rec in by_cid.items():
        if len(rec["shloka_ids"]) >= 2:
            hubs.append(
                {
                    "concept_id": cid,
                    "name": rec["name"],
                    "tradition": rec["tradition"],
                    "description": rec["description"],
                    "source_reference": rec["source_reference"],
                    "shloka_count": len(rec["shloka_ids"]),
                    "shloka_ids": sorted(rec["shloka_ids"]),
                    "shloka_labels": sorted(rec["shloka_labels"]),
                    "puta_ids": sorted(rec["puta_ids"]),
                    "trigger_words": sorted(rec["trigger_words"]),
                }
            )
    hubs.sort(key=lambda h: (-h["shloka_count"], h["name"]))
    return hubs
