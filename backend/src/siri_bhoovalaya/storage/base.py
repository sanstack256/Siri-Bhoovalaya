"""Abstract object storage adapter interface (S3-compatible)."""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class StoredObject:
    uri: str
    bucket: str
    key: str
    sha256: str
    size_bytes: int
    content_type: str


class ObjectStorageAdapter(ABC):
    @abstractmethod
    def ensure_buckets(self) -> list[str]:
        """Ensure required buckets exist."""

    @abstractmethod
    def put_bytes(
        self,
        bucket: str,
        key: str,
        data: bytes,
        content_type: str = "application/octet-stream",
        immutable: bool = False,
    ) -> StoredObject:
        """Persist bytes to object storage and return verified metadata."""

    @abstractmethod
    def get_bytes(self, uri: str) -> bytes:
        """Retrieve raw bytes for a logical s3://bucket/key URI."""

    @abstractmethod
    def exists(self, uri: str) -> bool:
        """Check whether an object exists."""

    @abstractmethod
    def delete(self, uri: str) -> None:
        """Delete an object by logical URI."""

    @abstractmethod
    def health_check(self) -> tuple[bool, float, dict | None, str | None]:
        """Check storage connectivity and latency."""
