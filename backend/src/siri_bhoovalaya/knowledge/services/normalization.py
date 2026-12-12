"""Versioned text normalization preserving original historical passages intact."""

import re
import unicodedata

NORMALIZATION_VERSION = "norm-v1.0"
_WS_RE = re.compile(r"\s+")


def normalize_passage_text(original_text: str) -> dict:
    """Apply deterministic, reversible-provenance Unicode NFC + whitespace normalization.

    Never overwrites original_text.
    """
    rules_applied: list[str] = []
    text = unicodedata.normalize("NFC", original_text)
    if text != original_text:
        rules_applied.append("unicode_nfc")
    collapsed = _WS_RE.sub(" ", text).strip()
    if collapsed != text:
        rules_applied.append("whitespace_collapse")
    return {
        "normalization_version": NORMALIZATION_VERSION,
        "normalized_text": collapsed,
        "rules_applied": rules_applied,
    }
