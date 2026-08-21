"""Object storage adapters: local filesystem and S3-compatible services."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import ipaddress
import shutil
import time
from abc import ABC, abstractmethod
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple
from urllib.parse import quote, unquote, urlparse

from boombuble.config import get_settings
from boombuble.logging_setup import get_logger

log = get_logger(__name__)


def s3_addressing_style_for_endpoint(
    endpoint_url: str | None, addressing_style: str
) -> str:
    """Resolve ``auto`` to virtual-hosted OSS or path-style everywhere else."""

    if addressing_style != "auto":
        return addressing_style
    host = urlparse(endpoint_url or "").hostname or ""
    return "virtual" if host.endswith(".aliyuncs.com") else "path"


def object_public_url(
    key: str,
    *,
    bucket: str,
    endpoint_url: str | None = None,
    public_base_url: str = "",
    addressing_style: str = "path",
) -> str:
    """Browser-facing object URL for a stored key."""

    object_key = key.lstrip("/")
    custom = (public_base_url or "").strip().rstrip("/")
    if custom:
        return f"{custom}/{object_key}" if object_key else custom

    parsed = urlparse(endpoint_url or "")
    host = parsed.hostname or ""
    scheme = (parsed.scheme or "https").lower()
    if scheme not in {"http", "https"}:
        scheme = "https"
    style = s3_addressing_style_for_endpoint(endpoint_url, addressing_style)
    if not host:
        return f"https://{bucket}.s3.amazonaws.com/{object_key}"
    if style == "virtual":
        virtual_host = host if host.startswith(f"{bucket}.") else f"{bucket}.{host}"
        return f"{scheme}://{virtual_host}/{object_key}"
    return f"{scheme}://{host}/{bucket}/{object_key}"


def object_key_from_uri(
    uri: str,
    *,
    bucket: str = "",
    endpoint_url: str | None = None,
    public_base_url: str = "",
) -> str:
    """Extract an object key from s3://, public HTTPS, path-style, or bare keys."""

    value = str(uri).strip()
    if not value:
        return ""
    if "://" not in value:
        return value.lstrip("/")

    parsed = urlparse(value)
    scheme = (parsed.scheme or "").lower()
    path = unquote(parsed.path or "").lstrip("/")
    if scheme == "s3":
        return path
    if scheme not in {"http", "https"}:
        return path or value.lstrip("/")

    host = (parsed.hostname or "").lower().rstrip(".")
    public = (public_base_url or "").strip()
    if public:
        public_parsed = urlparse(public if "://" in public else f"https://{public}")
        public_host = (public_parsed.hostname or "").lower().rstrip(".")
        public_prefix = (public_parsed.path or "").strip("/")
        if host == public_host:
            if not public_prefix:
                return path
            prefix = f"{public_prefix}/"
            if path.startswith(prefix):
                return path[len(prefix):]
            if path == public_prefix:
                return ""

    endpoint_host = (urlparse(endpoint_url or "").hostname or "").lower().rstrip(".")
    if bucket:
        virtual_host = f"{bucket}.{endpoint_host}" if endpoint_host else ""
        if host and (host == virtual_host or host.startswith(f"{bucket}.")):
            return path
        if endpoint_host and host == endpoint_host:
            prefix = f"{bucket}/"
            if path.startswith(prefix):
                return path[len(prefix):]
            if path == bucket:
                return ""
        prefix = f"{bucket}/"
        if path.startswith(prefix):
            return path[len(prefix):]
    return path


def _is_persistable_public_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        return False
    host = parsed.hostname.strip().lower().rstrip(".")
    if host == "localhost" or host.endswith(".localhost"):
        return False
    if host.endswith(".r2.cloudflarestorage.com"):
        return False
    if "internal" in host.split("."):
        return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return True
    return False


def oss_v1_presigned_get_url(
    *,
    access_key: str,
    secret_key: str,
    bucket: str,
    key: str,
    expires_at: int,
    base_url: str,
) -> str:
    """Aliyun OSS URL signature v1. Always sign CanonicalizedResource /{bucket}/{key}."""

    object_key = key.lstrip("/")
    canonical_resource = f"/{bucket}/{object_key}"
    string_to_sign = f"GET\n\n\n{int(expires_at)}\n{canonical_resource}"
    digest = hmac.new(
        secret_key.encode("utf-8"),
        string_to_sign.encode("utf-8"),
        hashlib.sha1,
    ).digest()
    signature = quote(base64.b64encode(digest).decode("ascii"), safe="")
    return (
        f"{base_url.rstrip('/')}/{quote(object_key, safe='/')}"
        f"?OSSAccessKeyId={quote(access_key, safe='')}"
        f"&Expires={int(expires_at)}"
        f"&Signature={signature}"
    )


def persist_object_uri(
    key: str,
    *,
    bucket: str,
    endpoint_url: str | None = None,
    public_base_url: str = "",
    addressing_style: str = "path",
) -> str:
    """URI written to artifacts/assets: public HTTPS when possible, else s3://."""

    object_key = key.lstrip("/")
    derived = object_public_url(
        object_key,
        bucket=bucket,
        endpoint_url=endpoint_url,
        public_base_url=public_base_url,
        addressing_style=addressing_style,
    )
    if _is_persistable_public_url(derived):
        return derived
    return f"s3://{bucket}/{object_key}"


class ObjectStream(NamedTuple):
    """Chunked read handle for streaming an object with optional byte range.

    ``chunks`` is a *sync* iterator; Starlette consumes sync iterators in a
    worker thread so the event loop is never blocked by transfer IO.
    """

    chunks: Iterator[bytes]
    status: int = 200
    start: int = 0
    end: int | None = None
    total_size: int | None = None
    content_range: str | None = None
    etag: str | None = None

    @property
    def length(self) -> int | None:
        if self.end is not None:
            return self.end - self.start + 1
        return self.total_size


def parse_range_header(header: str | None) -> tuple[int | None, int | None] | None:
    """Parse a single-range ``Range`` header into open-ended (start, end).

    Returns ``None`` when the header is absent or malformed (callers then serve
    the full object with 200). Semantics are unresolved: ``(None, None)`` means
    "from start", ``end`` may be ``None`` (open-ended), and suffix ranges keep
    ``start=None`` so each backend can resolve them against the object size.
    """

    if not header:
        return None
    value = header.strip()
    if not value.lower().startswith("bytes="):
        return None
    spec = value[len("bytes=") :].split(",")[0].strip()
    first, sep, last = spec.partition("-")
    first, last = first.strip(), last.strip()
    try:
        if sep and not first:
            # suffix range: bytes=-N (last N bytes)
            return (None, int(last))
        start = int(first)
        end = int(last) if sep and last else None
    except ValueError:
        return None
    if start < 0 or (end is not None and end < start):
        return None
    return (start, end)


def _resolve_range(
    start: int | None, end: int | None, size: int
) -> tuple[int, int]:
    """Resolve open-ended / suffix ranges against a known object size.

    ``end`` is ``size - 1`` (so ``-1`` for an empty object, yielding zero
    bytes rather than a phantom one-byte span).
    """

    if start is None:
        if end is None:
            return (0, size - 1)
        # suffix: last N bytes
        return (max(0, size - end), size - 1)
    if end is None:
        return (start, size - 1)
    return (start, min(end, size - 1))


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

    def presign_get_url(self, uri: str, *, expires_in: int = 3600) -> str | None:
        """Short-lived HTTPS GET URL for a provider to fetch this object.

        Local files cannot be signed. Callers must keep durable URIs in the
        graph and mint this URL at request time.
        """

        return None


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
        return await asyncio.to_thread(self._put_bytes_sync, key, data)

    def _put_bytes_sync(self, key: str, data: bytes) -> str:
        self._path_for_key(key).write_bytes(data)
        return self._uri(key)

    async def put_file(self, key: str, path: Path, content_type: str | None = None) -> str:
        return await asyncio.to_thread(self._put_file_sync, key, path)

    def _put_file_sync(self, key: str, path: Path) -> str:
        destination = self._path_for_key(key)
        shutil.copy2(path, destination)
        return self._uri(key)

    async def get_bytes(self, uri: str) -> bytes:
        return await asyncio.to_thread(self._get_bytes_sync, uri)

    def _get_bytes_sync(self, uri: str) -> bytes:
        return self._path_from_uri(uri).read_bytes()

    async def get_bytes_limited(self, uri: str, *, max_bytes: int) -> bytes:
        path = await asyncio.to_thread(self._path_from_uri, uri)
        size = await asyncio.to_thread(lambda p=path: p.stat().st_size)
        if size > max_bytes:
            raise ValueError(f"storage object exceeds the {max_bytes}-byte limit")
        return await asyncio.to_thread(lambda p=path: p.read_bytes())

    def open_stream(
        self, uri: str, *, start: int | None = None, end: int | None = None
    ) -> ObjectStream:
        """Chunked file read; resolves suffix ranges against the file size."""

        path = self._path_from_uri(uri)
        size = path.stat().st_size
        resolved_start, resolved_end = _resolve_range(start, end, size)
        if size > 0 and resolved_start >= size:
            raise ValueError(f"range not satisfiable for {size}-byte object")
        if size == 0 and (start is not None or end is not None):
            # Any range against an empty object is unsatisfiable (RFC 9110).
            raise ValueError("range not satisfiable for empty object")
        handle = open(path, "rb")
        if resolved_start:
            handle.seek(resolved_start)

        def chunks() -> Iterator[bytes]:
            try:
                remaining = resolved_end - resolved_start + 1
                while remaining > 0:
                    chunk = handle.read(min(1024 * 1024, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    yield chunk
            finally:
                handle.close()

        return ObjectStream(
            chunks=chunks(),
            status=206 if (start is not None or end is not None) else 200,
            start=resolved_start,
            end=resolved_end,
            total_size=size,
        )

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
        public_base_url: str = "",
    ) -> None:
        import boto3
        from botocore.config import Config

        self.bucket = bucket
        self._endpoint_url = endpoint_url
        self._access_key = access_key
        self._secret_key = secret_key
        self._public_base_url = (public_base_url or "").strip().rstrip("/")
        self._addressing_style = s3_addressing_style_for_endpoint(
            endpoint_url, addressing_style
        )
        self._client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=region,
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": self._addressing_style},
                # Alibaba Cloud OSS does not support boto3's default
                # streaming checksum trailer (AwsChunkedEncoding).
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            ),
        )

    def _uri(self, key: str) -> str:
        return persist_object_uri(
            key,
            bucket=self.bucket,
            endpoint_url=self._endpoint_url,
            public_base_url=self._public_base_url,
            addressing_style=self._addressing_style,
        )

    def _key_from_uri(self, uri: str) -> str:
        key = object_key_from_uri(
            uri,
            bucket=self.bucket,
            endpoint_url=self._endpoint_url,
            public_base_url=self._public_base_url,
        )
        if not key:
            raise ValueError("storage URI is missing an object key")
        return key

    async def put_bytes(self, key: str, data: bytes, content_type: str | None = None) -> str:
        extra = {"ContentType": content_type} if content_type else {}

        def _put() -> str:
            self._client.put_object(Bucket=self.bucket, Key=key.lstrip("/"), Body=data, **extra)
            return self._uri(key)

        return await asyncio.to_thread(_put)

    async def put_file(self, key: str, path: Path, content_type: str | None = None) -> str:
        kwargs: dict[str, object] = {
            "Filename": str(path),
            "Bucket": self.bucket,
            "Key": key.lstrip("/"),
        }
        if content_type:
            kwargs["ExtraArgs"] = {"ContentType": content_type}

        def _upload() -> str:
            self._client.upload_file(**kwargs)
            return self._uri(key)

        return await asyncio.to_thread(_upload)

    async def get_bytes(self, uri: str) -> bytes:
        def _get() -> bytes:
            response = self._client.get_object(Bucket=self.bucket, Key=self._key_from_uri(uri))
            return response["Body"].read()

        return await asyncio.to_thread(_get)

    async def get_bytes_limited(self, uri: str, *, max_bytes: int) -> bytes:
        def _get_limited() -> bytes:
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

        return await asyncio.to_thread(_get_limited)

    def resolve_local_path(self, uri: str) -> Path | None:
        return None

    def open_stream(
        self, uri: str, *, start: int | None = None, end: int | None = None
    ) -> ObjectStream:
        """Chunked S3 read with Range passthrough (never buffers the object)."""

        kwargs: dict[str, object] = {
            "Bucket": self.bucket,
            "Key": self._key_from_uri(uri),
        }
        ranged = start is not None or end is not None
        if ranged:
            if start is None:
                kwargs["Range"] = f"bytes=-{end}"
            elif end is None:
                kwargs["Range"] = f"bytes={start}-"
            else:
                kwargs["Range"] = f"bytes={start}-{end}"
        response = self._client.get_object(**kwargs)
        content_range = response.get("ContentRange")
        etag = response.get("ETag")
        body = response["Body"]
        total: int | None
        resolved_start, resolved_end = 0, None
        if content_range:
            # e.g. "bytes 100-199/1234"
            _, _, total_raw = content_range.partition("/")
            try:
                total = int(total_raw)
            except ValueError:
                total = None
            span = content_range.split(" ", 1)[-1].split("/", 1)[0]
            first, _, last = span.partition("-")
            try:
                resolved_start = int(first)
                resolved_end = int(last)
            except ValueError:
                pass
        else:
            declared = response.get("ContentLength")
            total = int(declared) if declared is not None else None
            if total is not None:
                resolved_end = total - 1

        def chunks() -> Iterator[bytes]:
            try:
                yield from body.iter_chunks(chunk_size=1024 * 1024)
            finally:
                body.close()

        return ObjectStream(
            chunks=chunks(),
            status=206 if content_range else 200,
            start=resolved_start,
            end=resolved_end,
            total_size=total,
            content_range=content_range,
            etag=etag,
        )

    def presign_get_url(self, uri: str, *, expires_in: int = 3600) -> str | None:
        key = self._key_from_uri(uri)
        ttl = max(60, min(int(expires_in), 7 * 24 * 3600))
        endpoint_host = (urlparse(self._endpoint_url or "").hostname or "").lower()
        if "aliyuncs.com" in endpoint_host:
            # MiniMax/Seedance fetch this URL themselves. Do not sign the
            # browser CDN (STORAGE_PUBLIC_BASE_URL): that host may sit behind
            # a cert/hostname mismatch and does not verify OSS query signatures.
            base_url = f"https://{self.bucket}.{endpoint_host}"
            return oss_v1_presigned_get_url(
                access_key=self._access_key,
                secret_key=self._secret_key,
                bucket=self.bucket,
                key=key,
                expires_at=int(time.time()) + ttl,
                base_url=base_url,
            )
        try:
            return self._client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.bucket, "Key": key},
                ExpiresIn=ttl,
            )
        except Exception:  # noqa: BLE001
            log.warning("storage_presign_failed", key=key[:80])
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
            public_base_url=settings.storage_public_base_url,
        )
    if settings.storage_backend == "s3":
        log.info("storage_backend", backend="s3", bucket=settings.s3_bucket)
        addressing_style = s3_addressing_style_for_endpoint(
            settings.s3_endpoint_url, settings.s3_addressing_style
        )
        return S3Storage(
            endpoint_url=settings.s3_endpoint_url,
            access_key=settings.s3_access_key,
            secret_key=settings.s3_secret_key,
            bucket=settings.s3_bucket,
            region=settings.s3_region,
            addressing_style=addressing_style,
            public_base_url=settings.storage_public_base_url,
        )
    log.info("storage_backend", backend="local", root=settings.storage_local_root)
    return LocalStorage(settings.storage_local_root)
