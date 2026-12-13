"""Abstract OCR and visual-model recognition contracts with multi-candidate provenance and
explicit uncertainty explanations.
"""

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class OCRCandidate:
    text: str
    score: float  # Raw engine score (NOT claimed to be a calibrated probability)
    interpretation_type: str = "unknown"  # numeric | kannada_script | coordinate_pair | mixed | unknown
    numeric_value: int | None = None
    script_hint: str | None = None
    recipe: str | None = None
    engine: str = "tesseract"


@dataclass
class OCRResult:
    engine_name: str
    model_version: str
    preprocessing_recipe: str
    raw_text: str | None
    confidence: float | None
    candidates: list[OCRCandidate]
    memoized: bool = False
    numerical_candidates: list[int] = field(default_factory=list)
    script_candidates: list[str] = field(default_factory=list)
    is_uncertain: bool = True
    uncertainty_explanation: str | None = None
    cv_diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_candidate_dicts(self) -> list[dict[str, Any]]:
        return [asdict(c) for c in self.candidates]

    def to_metadata_dict(self) -> dict[str, Any]:
        return {
            "numerical_candidates": self.numerical_candidates,
            "script_candidates": self.script_candidates,
            "is_uncertain": self.is_uncertain,
            "uncertainty_explanation": self.uncertainty_explanation,
            "cv_diagnostics": self.cv_diagnostics,
        }


class OCRAdapter(ABC):
    @abstractmethod
    def available_languages(self) -> list[str]:
        """Return language packs actually installed and verified on the host."""

    @abstractmethod
    def recognize_cell(
        self,
        image_bytes: bytes,
        mode: str = "numeric",
        lang: str | None = None,
    ) -> OCRResult:
        """Run multi-candidate recognition on a single segmented cell crop."""

    @abstractmethod
    def recognize_region(
        self,
        image_bytes: bytes,
        lang: str | None = None,
    ) -> OCRResult:
        """Run OCR on a prose or metadata region."""
