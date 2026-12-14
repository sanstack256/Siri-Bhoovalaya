"""Historical-aware document chunker preserving dictionary, grammar, literary, and epigraphic structure.

Never applies naive fixed-length slicing across dictionary headwords, grammar rules, or verses.
Treats all ingested historical text as untrusted data (sanitizing prompt-injection patterns
separately while keeping original Unicode untouched).
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
import unicodedata
from typing import Any

from graphrag_sdk import TextChunk, TextChunks


_PROMPT_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"system\s*:\s*", re.IGNORECASE),
    re.compile(r"</?context>", re.IGNORECASE),
]


def normalize_historical_text(text: str) -> str:
    """Language-aware Unicode NFC normalization without mutating the original source text."""
    nfc = unicodedata.normalize("NFC", text or "")
    # Collapse excess whitespace while keeping Kannada/Devanagari/IAST diacritics intact
    return re.sub(r"\s+", " ", nfc).strip()


def sanitize_for_llm_prompt(text: str) -> str:
    """Neutralize prompt-injection attempts in untrusted historical source text before LLM prompting."""
    cleaned = text or ""
    for pat in _PROMPT_INJECTION_PATTERNS:
        cleaned = pat.sub("[REDACTED_INSTRUCTION_LIKE_TEXT]", cleaned)
    return cleaned


@dataclass
class HistoricalChunkSpec:
    chunk_index: int
    chunk_type: str  # DICTIONARY_ENTRY | LITERARY_PASSAGE | GRAMMAR_RULE | INSCRIPTION | COMMENTARY
    headword: str | None
    lemma: str | None
    language: str
    historical_stage: str | None
    transliteration: str | None
    original_text: str
    normalized_text: str
    meaning_summary: str | None
    grammatical_info: dict[str, Any] | None
    page_or_folio: str | None
    evidence_category: str
    checksum: str


def _chunk_checksum(doc_id: str, chunk_type: str, original_text: str, page_or_folio: str | None) -> str:
    raw = f"{doc_id}|{chunk_type}|{page_or_folio or ''}|{original_text}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def chunk_dictionary_entries(
    *,
    document_id: str,
    entries: list[dict[str, Any]],
    default_language: str,
    evidence_category: str = "HISTORICAL_DICTIONARY",
) -> list[HistoricalChunkSpec]:
    """Keep each dictionary entry intact: headword + transliteration + grammar + meanings + examples."""
    chunks: list[HistoricalChunkSpec] = []
    for idx, entry in enumerate(entries):
        headword = str(entry.get("headword", "")).strip()
        lemma = str(entry.get("lemma") or headword).strip()
        translit = str(entry.get("transliteration", "")).strip()
        lang = str(entry.get("language") or default_language).strip()
        stage = entry.get("historical_stage")
        pos = entry.get("part_of_speech")
        root = entry.get("root_word")
        meanings = entry.get("meanings") or []
        meaning_texts = [
            f"{m.get('meaning')} [{m.get('evidence_type', 'ATTESTED')}]"
            if isinstance(m, dict)
            else str(m)
            for m in meanings
        ]
        usage = entry.get("attested_usage") or ""
        page = entry.get("page_or_folio")

        lines = [
            f"Headword: {headword} ({translit})",
            f"Lemma: {lemma} | Language: {lang}" + (f" ({stage})" if stage else ""),
        ]
        if pos or root:
            lines.append(f"Grammar: POS={pos or 'unspecified'}" + (f", Root={root}" if root else ""))
        if meaning_texts:
            lines.append("Meanings: " + "; ".join(meaning_texts))
        if usage:
            lines.append(f"Attested Usage: {usage}")
        if page:
            lines.append(f"Provenance: {page}")

        original_text = "\n".join(lines)
        chunks.append(
            HistoricalChunkSpec(
                chunk_index=idx,
                chunk_type="DICTIONARY_ENTRY",
                headword=headword or None,
                lemma=lemma or None,
                language=lang,
                historical_stage=stage,
                transliteration=translit or None,
                original_text=original_text,
                normalized_text=normalize_historical_text(original_text),
                meaning_summary="; ".join(meaning_texts) if meaning_texts else None,
                grammatical_info={
                    "part_of_speech": pos,
                    "root_word": root,
                    "morphological_form": entry.get("morphological_form"),
                    "features": entry.get("grammatical_features") or {},
                },
                page_or_folio=page,
                evidence_category=evidence_category,
                checksum=_chunk_checksum(document_id, "DICTIONARY_ENTRY", original_text, page),
            )
        )
    return chunks


def chunk_literary_or_grammar_text(
    *,
    document_id: str,
    raw_text: str,
    chunk_type: str,
    language: str,
    historical_stage: str | None = None,
    page_or_folio: str | None = None,
    evidence_category: str = "PRIMARY_HISTORICAL_SOURCE",
) -> list[HistoricalChunkSpec]:
    """Split literary verses, grammar rules, or inscriptions on structural boundaries (blank lines / verse markers)."""
    blocks = [b.strip() for b in re.split(r"\n\s*\n+", raw_text or "") if b.strip()]
    if not blocks and raw_text.strip():
        blocks = [raw_text.strip()]

    chunks: list[HistoricalChunkSpec] = []
    for idx, block in enumerate(blocks):
        chunks.append(
            HistoricalChunkSpec(
                chunk_index=idx,
                chunk_type=chunk_type,
                headword=None,
                lemma=None,
                language=language,
                historical_stage=historical_stage,
                transliteration=None,
                original_text=block,
                normalized_text=normalize_historical_text(block),
                meaning_summary=None,
                grammatical_info=None,
                page_or_folio=page_or_folio,
                evidence_category=evidence_category,
                checksum=_chunk_checksum(document_id, chunk_type, block, page_or_folio),
            )
        )
    return chunks


def historical_sdk_chunker(text: str) -> TextChunks:
    """`graphrag_sdk.CallableChunking`-compatible chunker for unstructured historical sources."""
    blocks = [b.strip() for b in re.split(r"\n\s*\n+", text or "") if b.strip()]
    if not blocks:
        blocks = [(text or "").strip()]
    return TextChunks(chunks=[TextChunk(content=b, index=i) for i, b in enumerate(blocks) if b])
