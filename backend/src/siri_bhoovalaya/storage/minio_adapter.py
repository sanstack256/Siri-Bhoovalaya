"""MinIO S3-compatible object storage adapter implementation."""

import hashlib
import io
import time
from minio import Minio
from minio.error import S3Error

from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.logging_config import get_logger
from siri_bhoovalaya.storage.base import ObjectStorageAdapter, StoredObject

logger = get_logger(__name__)


def parse_storage_uri(uri: str) -> tuple[str, str]:
    if not uri.startswith("s3://"):
        raise ValueError(f"Invalid storage URI format: {uri}")
    remainder = uri[len("s3://") :]
    if "/" not in remainder:
        raise ValueError(f"Storage URI missing key: {uri}")
    bucket, key = remainder.split("/", 1)
    if not bucket or not key:
        raise ValueError(f"Invalid storage URI components: {uri}")
    return bucket, key


class MinIOStorageAdapter(ObjectStorageAdapter):
    def __init__(self) -> None:
        self.settings = get_settings()
        self.client = Minio(
            endpoint=self.settings.minio_endpoint,
            access_key=self.settings.minio_access_key,
            secret_key=self.settings.minio_secret_key,
            secure=self.settings.minio_secure,
            region=self.settings.minio_region,
        )
        self._buckets = [
            self.settings.minio_bucket_originals,
            self.settings.minio_bucket_derived,
            self.settings.minio_bucket_exports,
        ]

    def ensure_buckets(self) -> list[str]:
        created: list[str] = []
        for bucket in self._buckets:
            if not self.client.bucket_exists(bucket):
                self.client.make_bucket(bucket)
                created.append(bucket)
                logger.info("minio_bucket_created", bucket=bucket)
        return created

    def put_bytes(
        self,
        bucket: str,
        key: str,
        data: bytes,
        content_type: str = "application/octet-stream",
        immutable: bool = False,
    ) -> StoredObject:
        uri = f"s3://{bucket}/{key}"
        if immutable and self.exists(uri):
            raise FileExistsError(f"Immutable object already exists at {uri}")

        if not self.client.bucket_exists(bucket):
            self.client.make_bucket(bucket)

        digest = hashlib.sha256(data).hexdigest()
        stream = io.BytesIO(data)
        self.client.put_object(
            bucket_name=bucket,
            object_name=key,
            data=stream,
            length=len(data),
            content_type=content_type,
            metadata={"x-amz-meta-sha256": digest},
        )
        return StoredObject(
            uri=uri,
            bucket=bucket,
            key=key,
            sha256=digest,
            size_bytes=len(data),
            content_type=content_type,
        )

    def get_bytes(self, uri: str) -> bytes:
        bucket, key = parse_storage_uri(uri)
        response = self.client.get_object(bucket, key)
        try:
            return response.read()
        finally:
            response.close()
            response.release_conn()

    def exists(self, uri: str) -> bool:
        bucket, key = parse_storage_uri(uri)
        try:
            self.client.stat_object(bucket, key)
            return True
        except S3Error as exc:
            if exc.code in ("NoSuchKey", "NoSuchBucket", "NotFound"):
                return False
            raise

    def delete(self, uri: str) -> None:
        bucket, key = parse_storage_uri(uri)
        self.client.remove_object(bucket, key)

    def health_check(self) -> tuple[bool, float, dict | None, str | None]:
        start = time.perf_counter()
        try:
            buckets = [b.name for b in self.client.list_buckets()]
            return (
                True,
                (time.perf_counter() - start) * 1000.0,
                {"buckets": buckets},
                None,
            )
        except Exception as exc:  # noqa: BLE001
            return False, (time.perf_counter() - start) * 1000.0, None, str(exc)


_storage_adapter: MinIOStorageAdapter | None = None


def get_storage() -> MinIOStorageAdapter:
    global _storage_adapter
    if _storage_adapter is None:
        _storage_adapter = MinIOStorageAdapter()
    return _storage_adapter
