"""Object storage adapters: local filesystem and S3-compatible services."""

from __future__ import annotations

import shutil
from abc import ABC, abstractmethod
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from boombuble.config import get_settings
from boombuble.logging_setup import get_logger

log = get_logger(__name__)


class StorageBackend(ABC):
    @abstractmethod
    async def put_bytes(self, key: str, data: bytes, content_type: str | None = None) -> str:
        """Upload bytes and return a durable storage URI."""

    @abstractmethod
    async def put_file(self, key: str, path: Path, content_type: str | None = None) -> str:
        """Upload a local file and return a durable storage URI."""

    @abstractmethod
    async def get_bytes(self, uri: str) -> bytes:
        """Read object bytes by URI."""

    async def get_bytes_limited(self, uri: str, *, max_bytes: int) -> bytes:
        """Read an object without accepting a payload beyond ``max_bytes``."""

        data = await self.get_bytes(uri)
        if len(data) > max_bytes:
            raise ValueError(f"storage object exceeds the {max_bytes}-byte limit")
        return data

    @abstractmethod
    def resolve_local_path(self, uri: str) -> Path | None:
        """Return a local path when the backend can expose one."""


class LocalStorage(StorageBackend):
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path_for_key(self, key: str) -> Path:
        safe = key.lstrip("/")
        path = (self.root / safe).resolve()
        if path != self.root and self.root not in path.parents:
            raise ValueError(f"invalid storage key: {key}")
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def _path_from_uri(self, uri: str) -> Path:
        if uri.startswith("file://"):
            path = Path(urlparse(uri).path).resolve()
            if path != self.root and self.root not in path.parents:
                raise ValueError("storage URI is outside the configured local root")
            return path
        return self._path_for_key(uri)

    def _uri(self, key: str) -> str:
        return f"file://{self._path_for_key(key)}"

    async def put_bytes(self, key: str, data: bytes, content_type: str | None = None) -> str:
        self._path_for_key(key).write_bytes(data)
        return self._uri(key)

    async def put_file(self, key: str, path: Path, content_type: str | None = None) -> str:
        destination = self._path_for_key(key)
        shutil.copy2(path, destination)
        return self._uri(key)

    async def get_bytes(self, uri: str) -> bytes:
        return self._path_from_uri(uri).read_bytes()

    async def get_bytes_limited(self, uri: str, *, max_bytes: int) -> bytes:
        path = self._path_from_uri(uri)
        if path.stat().st_size > max_bytes:
            raise ValueError(f"storage object exceeds the {max_bytes}-byte limit")
        return path.read_bytes()

    def resolve_local_path(self, uri: str) -> Path | None:
        return self._path_from_uri(uri)


class S3Storage(StorageBackend):
    """S3-compatible storage for MinIO, AWS S3, Cloudflare R2, and peers."""

    def __init__(
        self,
        *,
        endpoint_url: str | None,
        access_key: str,
        secret_key: str,
        bucket: str,
        region: str = "us-east-1",
        addressing_style: str = "path",
    ) -> None:
        import boto3
        from botocore.config import Config

        self.bucket = bucket
        self._client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=region,
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": addressing_style},
                # Alibaba Cloud OSS does not support boto3's default
                # streaming checksum trailer (AwsChunkedEncoding).
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            ),
        )

    def _uri(self, key: str) -> str:
        return f"s3://{self.bucket}/{key.lstrip('/')}"

    @staticmethod
    def _key_from_uri(uri: str) -> str:
        if uri.startswith("s3://"):
            return urlparse(uri).path.lstrip("/")
        return uri.lstrip("/")

    async def put_bytes(self, key: str, data: bytes, content_type: str | None = None) -> str:
        extra = {"ContentType": content_type} if content_type else {}
        self._client.put_object(Bucket=self.bucket, Key=key.lstrip("/"), Body=data, **extra)
        return self._uri(key)

    async def put_file(self, key: str, path: Path, content_type: str | None = None) -> str:
        kwargs: dict[str, object] = {
            "Filename": str(path),
            "Bucket": self.bucket,
            "Key": key.lstrip("/"),
        }
        if content_type:
            kwargs["ExtraArgs"] = {"ContentType": content_type}
        self._client.upload_file(**kwargs)
        return self._uri(key)

    async def get_bytes(self, uri: str) -> bytes:
        response = self._client.get_object(Bucket=self.bucket, Key=self._key_from_uri(uri))
        return response["Body"].read()

    async def get_bytes_limited(self, uri: str, *, max_bytes: int) -> bytes:
        response = self._client.get_object(Bucket=self.bucket, Key=self._key_from_uri(uri))
        declared = int(response.get("ContentLength") or 0)
        if declared > max_bytes:
            response["Body"].close()
            raise ValueError(f"storage object exceeds the {max_bytes}-byte limit")
        chunks: list[bytes] = []
        total = 0
        try:
            for chunk in response["Body"].iter_chunks(chunk_size=1024 * 1024):
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError(f"storage object exceeds the {max_bytes}-byte limit")
                chunks.append(chunk)
        finally:
            response["Body"].close()
        return b"".join(chunks)

    def resolve_local_path(self, uri: str) -> Path | None:
        return None


@lru_cache
def get_storage() -> StorageBackend:
    settings = get_settings()
    if settings.storage_backend == "r2":
        endpoint = settings.r2_endpoint
        if not endpoint or not settings.r2_access_key or not settings.r2_secret_key:
            raise RuntimeError("R2 storage requires R2_ACCOUNT_ID / R2_ACCESS_KEY / R2_SECRET_KEY")
        log.info("storage_backend", backend="r2", bucket=settings.r2_bucket)
        return S3Storage(
            endpoint_url=endpoint,
            access_key=settings.r2_access_key,
            secret_key=settings.r2_secret_key,
            bucket=settings.r2_bucket,
            region="auto",
        )
    if settings.storage_backend == "s3":
        log.info("storage_backend", backend="s3", bucket=settings.s3_bucket)
        addressing_style = settings.s3_addressing_style
        if addressing_style == "auto":
            endpoint_host = urlparse(settings.s3_endpoint_url or "").hostname or ""
            addressing_style = (
                "virtual" if endpoint_host.endswith(".aliyuncs.com") else "path"
            )
        return S3Storage(
            endpoint_url=settings.s3_endpoint_url,
            access_key=settings.s3_access_key,
            secret_key=settings.s3_secret_key,
            bucket=settings.s3_bucket,
            region=settings.s3_region,
            addressing_style=addressing_style,
        )
    log.info("storage_backend", backend="local", root=settings.storage_local_root)
    return LocalStorage(settings.storage_local_root)
