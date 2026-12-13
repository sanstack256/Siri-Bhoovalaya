"""Configurable external Visual Model Adapter interface for complementary glyph/character
recognition (strictly opt-in via environment variables; NEVER fabricates outputs).

When `SB_VISION_MODEL_ENDPOINT` and `SB_VISION_MODEL_NAME` are unset, `is_configured()` returns
False and recognition returns an empty unconfigured result cleanly without guessing.
"""

import base64
import json
import os
import urllib.request
from typing import Any

from siri_bhoovalaya.logging_config import get_logger
from siri_bhoovalaya.services.ocr.base import OCRCandidate, OCRResult

logger = get_logger(__name__)


class ConfigurableVisualModelAdapter:
    """Provider-agnostic OpenAI-compatible multimodal vision adapter for cell glyph recognition."""

    def __init__(
        self,
        endpoint: str | None = None,
        model_name: str | None = None,
        api_key: str | None = None,
        timeout_seconds: float = 15.0,
    ) -> None:
        self.endpoint = (endpoint or os.environ.get("SB_VISION_MODEL_ENDPOINT", "")).strip()
        self.model_name = (model_name or os.environ.get("SB_VISION_MODEL_NAME", "")).strip()
        self.api_key = (api_key or os.environ.get("SB_VISION_MODEL_API_KEY", "")).strip()
        self.timeout_seconds = timeout_seconds

    def is_configured(self) -> bool:
        return bool(self.endpoint and self.model_name)

    def status(self) -> dict[str, Any]:
        return {
            "provider": "configurable_visual_model",
            "configured": self.is_configured(),
            "model_name": self.model_name or None,
            "endpoint_configured": bool(self.endpoint),
        }

    def recognize_cell(
        self,
        image_bytes: bytes,
        mode: str = "mixed",
        script_hint: str | None = None,
    ) -> OCRResult | None:
        """Invoke configured vision endpoint to produce ranked glyph candidates without inventing values."""
        if not self.is_configured():
            return None

        b64 = base64.b64encode(image_bytes).decode("ascii")
        prompt = (
            "Transcribe ONLY what is visibly printed in this single archival manuscript cell crop. "
            f"Expected content category: {mode}. Script context: {script_hint or 'Kannada/Indic/Arabic numerals'}. "
            "Respond strictly as JSON with keys: "
            "'candidates': [{\"text\": string, \"score\": float 0..1, \"interpretation_type\": string}], "
            "'uncertainty_explanation': string or null. "
            "If the cell is blank, blurred, or illegible, return an empty candidates array and explain why. "
            "Never guess or invent unseen symbols."
        )

        body = {
            "model": self.model_name,
            "temperature": 0.0,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{b64}"},
                        },
                    ],
                }
            ],
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        req = urllib.request.Request(
            self.endpoint,
            data=json.dumps(body).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                raw_resp = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            logger.warning("visual_model_adapter_request_failed", error=str(exc))
            return None

        try:
            content = raw_resp["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            raw_cands = parsed.get("candidates", [])
            candidates: list[OCRCandidate] = []
            num_cands: list[int] = []
            script_cands: list[str] = []
            for item in raw_cands[:5]:
                txt = str(item.get("text", "")).strip()
                if not txt:
                    continue
                sc = max(0.0, min(1.0, float(item.get("score", 0.0))))
                itype = str(item.get("interpretation_type", "unknown"))
                nval = int(txt) if txt.isdigit() else None
                if nval is not None and nval not in num_cands:
                    num_cands.append(nval)
                if any("\u0C80" <= ch <= "\u0CFF" for ch in txt) and txt not in script_cands:
                    script_cands.append(txt)
                candidates.append(
                    OCRCandidate(
                        text=txt,
                        score=round(sc, 4),
                        interpretation_type=itype,
                        numeric_value=nval,
                        script_hint=script_hint,
                        recipe="visual_model_direct",
                        engine=f"vision:{self.model_name}",
                    )
                )
            top = candidates[0] if candidates else None
            unc = parsed.get("uncertainty_explanation")
            return OCRResult(
                engine_name=f"vision:{self.model_name}",
                model_version=self.model_name,
                preprocessing_recipe="visual_model_direct",
                raw_text=top.text if top else None,
                confidence=top.score if top else None,
                candidates=candidates,
                numerical_candidates=num_cands,
                script_candidates=script_cands,
                is_uncertain=bool(unc or not top or top.score < 0.75 or len(candidates) > 1),
                uncertainty_explanation=unc,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("visual_model_adapter_parse_failed", error=str(exc))
            return None


_visual_adapter: ConfigurableVisualModelAdapter | None = None


def get_visual_model_adapter() -> ConfigurableVisualModelAdapter:
    global _visual_adapter
    if _visual_adapter is None:
        _visual_adapter = ConfigurableVisualModelAdapter()
    return _visual_adapter
