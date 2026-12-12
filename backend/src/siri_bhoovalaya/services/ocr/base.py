"""Abstract OCR adapter contract and observation result structures."""

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass


@dataclass
class OCRCandidate:
    text: str
    score: float  # Raw engine score (NOT claimed to be a calibrated probability)


@dataclass
class OCRResult:
    engine_name: str
    model_version: str
    preprocessing_recipe: str
    raw_text: str | None
    confidence: float | None
    candidates: list[OCRCandidate]
    memoized: bool = False

    def to_candidate_dicts(self) -> list[dict]:
        return [asdict(c) for c in self.candidates]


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
        """Run OCR on a single segmented cell crop."""

    @abstractmethod
    def recognize_region(
        self,
        image_bytes: bytes,
        lang: str | None = None,
    ) -> OCRResult:
        """Run OCR on a prose or metadata region."""
