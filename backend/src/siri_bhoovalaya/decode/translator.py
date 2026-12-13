"""Stage-separated English translation service for already-decoded original-language text.

Strictly enforces:
  NUMERICAL SEQUENCE -> VERIFIED PHONETIC MAPPING -> ORIGINAL-LANGUAGE CHARACTERS
  -> COMPOSED ORIGINAL TEXT -> ENGLISH TRANSLATION

Never translates directly from numbers, never alters the decoded original text,
and NEVER fabricates a translation when the original text is incomplete/uncertain
or when no translation model provider is configured.
"""

import json
from typing import Any

from siri_bhoovalaya.stage4.providers import (
    ModelInvocationError,
    ModelProviderUnavailableError,
    get_agent_model_adapter,
)


def translate_decoded_text(
    *,
    composed_original_text: str | None,
    decoding_status: str,
    detected_script: str | None = None,
    language_hint: str | None = None,
) -> dict[str, Any]:
    """Translate already-decoded original-language text to English if complete and provider is configured."""
    text = (composed_original_text or "").strip()
    if not text:
        return {
            "translation_status": "NOT_TRANSLATED_NO_ORIGINAL_TEXT",
            "english_translation": None,
            "detected_language": None,
            "language_uncertainty": "No composed original-language text is available to translate.",
            "provider": None,
            "model": None,
        }

    if decoding_status not in ("COMPLETE", "PARTIALLY_DECODED"):
        return {
            "translation_status": "NOT_TRANSLATED_UNRESOLVED_DECODE",
            "english_translation": None,
            "detected_language": None,
            "language_uncertainty": f"Decoding status is '{decoding_status}'; translation is withheld until original text is established.",
            "provider": None,
            "model": None,
        }

    adapter = get_agent_model_adapter("translator")
    st = adapter.status()
    if not st.available:
        return {
            "translation_status": "TRANSLATION_PROVIDER_UNAVAILABLE",
            "english_translation": None,
            "detected_language": language_hint,
            "language_uncertainty": (
                "No external translation/LLM provider configured (LLM_PROVIDER unset). "
                "Original decoded text is preserved intact above; translation is NOT fabricated."
            ),
            "provider": st.provider,
            "model": st.model,
        }

    try:
        resp = adapter.complete(
            [
                {
                    "role": "system",
                    "content": (
                        "You are a scholarly translator for classical Indic texts (Old Kannada, Sanskrit, Prakrit, Pali, Tamil, Telugu). "
                        "Translate ONLY the provided already-decoded original-language text into English. "
                        "Do NOT alter, guess, or fill in missing characters. If the text is fragmentary or the language is uncertain, "
                        "state that explicitly in uncertainty_notes. Return JSON with keys: "
                        "english_translation (string or null), detected_language (string), uncertainty_notes (string)."
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "original_text": text,
                            "detected_script": detected_script,
                            "language_hint": language_hint,
                            "decoding_status": decoding_status,
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
            response_schema={"type": "object"},
        )
        parsed = resp.structured_json if isinstance(resp.structured_json, dict) else {}
        return {
            "translation_status": "TRANSLATED",
            "english_translation": parsed.get("english_translation") or resp.content or None,
            "detected_language": parsed.get("detected_language") or language_hint or "Uncertain",
            "language_uncertainty": parsed.get("uncertainty_notes") or "Translation generated from decoded original text; verify against scholarly lexicon.",
            "provider": resp.provider,
            "model": resp.model,
        }
    except (ModelProviderUnavailableError, ModelInvocationError) as exc:
        return {
            "translation_status": "TRANSLATION_FAILED",
            "english_translation": None,
            "detected_language": language_hint,
            "language_uncertainty": f"Translation model invocation failed: {exc}",
            "provider": st.provider,
            "model": st.model,
        }
