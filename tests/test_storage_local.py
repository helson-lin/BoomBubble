import pytest

from boombuble.storage import base as storage_base
from boombuble.storage.base import LocalStorage, S3Storage


@pytest.mark.asyncio
async def test_local_put_get(tmp_path):
    store = LocalStorage(tmp_path)
    uri = await store.put_bytes("jobs/j1/hello.txt", b"hello", content_type="text/plain")
    assert uri.startswith("file://")
    data = await store.get_bytes(uri)
    assert data == b"hello"
    path = store.resolve_local_path(uri)
    assert path is not None
    assert path.read_text() == "hello"


def _fake_settings(backend: str, **overrides):
    from boombuble.config import Settings

    values = {
        "storage_backend": backend,
        "storage_local_root": "./data/storage",
        "s3_endpoint_url": "http://localhost:9000",
        "s3_access_key": "ak",
        "s3_secret_key": "sk",
        "s3_bucket": "bkt",
        "s3_region": "us-east-1",
        "r2_account_id": "acct123",
        "r2_endpoint_url": None,
        "r2_access_key": "r2ak",
        "r2_secret_key": "r2sk",
        "r2_bucket": "r2bkt",
        **overrides,
    }
    return Settings(**values)


def _patch_boto3(monkeypatch, calls):
    import sys

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            calls.append(kwargs)

    class _FakeBoto3:
        def client(self, *args, **kwargs):
            return _FakeClient(*args, **kwargs)

    monkeypatch.setitem(sys.modules, "boto3", _FakeBoto3())


def test_get_storage_r2_uses_r2_endpoint(monkeypatch):
    calls = []
    _patch_boto3(monkeypatch, calls)
    monkeypatch.setattr(
        storage_base, "get_settings", lambda: _fake_settings("r2")
    )
    storage_base.get_storage.cache_clear()
    store = storage_base.get_storage()
    assert isinstance(store, S3Storage)
    assert store.bucket == "r2bkt"
    assert calls[0]["endpoint_url"] == "https://acct123.r2.cloudflarestorage.com"
    assert calls[0]["region_name"] == "auto"


def test_get_storage_s3_uses_s3_config(monkeypatch):
    calls = []
    _patch_boto3(monkeypatch, calls)
    monkeypatch.setattr(
        storage_base, "get_settings", lambda: _fake_settings("s3")
    )
    storage_base.get_storage.cache_clear()
    store = storage_base.get_storage()
    assert isinstance(store, S3Storage)
    assert calls[0]["endpoint_url"] == "http://localhost:9000"
    assert calls[0]["region_name"] == "us-east-1"
    assert calls[0]["config"].s3["addressing_style"] == "path"
    assert calls[0]["config"].request_checksum_calculation == "when_required"
    assert calls[0]["config"].response_checksum_validation == "when_required"


def test_get_storage_aliyun_oss_uses_virtual_hosting(monkeypatch):
    calls = []
    _patch_boto3(monkeypatch, calls)
    monkeypatch.setattr(
        storage_base,
        "get_settings",
        lambda: _fake_settings(
            "s3",
            s3_endpoint_url="https://oss-cn-shanghai.aliyuncs.com",
            s3_region="cn-shanghai",
            s3_addressing_style="auto",
        ),
    )
    storage_base.get_storage.cache_clear()
    store = storage_base.get_storage()
    assert isinstance(store, S3Storage)
    assert calls[0]["config"].s3["addressing_style"] == "virtual"


def test_get_storage_r2_missing_credentials_raises(monkeypatch):
    monkeypatch.setattr(
        storage_base,
        "get_settings",
        lambda: _fake_settings("r2", r2_account_id="", r2_access_key=""),
    )
    storage_base.get_storage.cache_clear()
    with pytest.raises(RuntimeError, match="R2 storage requires"):
        storage_base.get_storage()


class _MemoryS3Client:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put_object(self, *, Bucket, Key, Body, **kwargs):
        self.objects[Key] = Body
        return {}

    def upload_file(self, *, Filename, Bucket, Key, ExtraArgs=None):
        from pathlib import Path

        self.objects[Key] = Path(Filename).read_bytes()
        return {}

    def generate_presigned_url(self, ClientMethod, Params, ExpiresIn):
        key = Params["Key"]
        bucket = Params["Bucket"]
        return (
            f"https://{bucket}.oss-cn-shanghai.aliyuncs.com/{key}"
            f"?X-Amz-Expires={ExpiresIn}&X-Amz-Signature=test"
        )

    def get_object(self, *, Bucket, Key, **kwargs):
        class _Body:
            def __init__(self, data: bytes) -> None:
                self._data = data

            def read(self):
                return self._data

            def close(self):
                return None

            def iter_chunks(self, chunk_size=1024 * 1024):
                if self._data:
                    yield self._data

        data = self.objects[Key]
        range_header = kwargs.get("Range")
        if range_header:
            assert range_header.startswith("bytes=")
            first, _, last = range_header[len("bytes=") :].partition("-")
            size = len(data)
            if not first:
                start = max(0, size - int(last))
                end = size - 1
            else:
                start = int(first)
                end = int(last) if last else size - 1
            sliced = data[start : end + 1]
            return {
                "Body": _Body(sliced),
                "ContentRange": f"bytes {start}-{end}/{size}",
                "ETag": '"etag-123"',
            }
        return {"Body": _Body(data), "ContentLength": len(data)}


def _s3_store(**kwargs) -> S3Storage:
    values = {
        "endpoint_url": "https://oss-cn-shanghai.aliyuncs.com",
        "access_key": "ak",
        "secret_key": "sk",
        "bucket": "boombubble",
        "region": "cn-shanghai",
        "addressing_style": "virtual",
        **kwargs,
    }
    store = S3Storage.__new__(S3Storage)
    store.bucket = values["bucket"]
    store._endpoint_url = values["endpoint_url"]
    store._public_base_url = (values.get("public_base_url") or "").strip().rstrip("/")
    store._access_key = values["access_key"]
    store._secret_key = values["secret_key"]
    store._addressing_style = storage_base.s3_addressing_style_for_endpoint(
        values["endpoint_url"], values["addressing_style"]
    )
    store._client = _MemoryS3Client()
    return store


@pytest.mark.asyncio
async def test_s3_put_persists_oss_public_url():
    store = _s3_store()
    uri = await store.put_bytes("jobs/j1/hello.png", b"png", content_type="image/png")
    assert uri == "https://boombubble.oss-cn-shanghai.aliyuncs.com/jobs/j1/hello.png"
    assert await store.get_bytes(uri) == b"png"
    assert await store.get_bytes("s3://boombubble/jobs/j1/hello.png") == b"png"


@pytest.mark.asyncio
async def test_s3_put_persists_configured_public_base_url():
    store = _s3_store(
        endpoint_url="https://acct123.r2.cloudflarestorage.com",
        bucket="r2bkt",
        region="auto",
        addressing_style="path",
        public_base_url="https://media.example.com",
    )
    uri = await store.put_bytes("jobs/j1/hello.png", b"png", content_type="image/png")
    assert uri == "https://media.example.com/jobs/j1/hello.png"
    assert store._key_from_uri(uri) == "jobs/j1/hello.png"
    assert await store.get_bytes(uri) == b"png"


@pytest.mark.asyncio
async def test_s3_put_persists_oss_custom_domain():
    store = _s3_store(public_base_url="https://oss.helson-lin.cn")
    uri = await store.put_bytes(
        "jobs/d9a50574-b085-4a44-82e6-e5cf20cb5f2a/v1/free/fn.jpg",
        b"png",
        content_type="image/jpeg",
    )
    assert uri == (
        "https://oss.helson-lin.cn/jobs/d9a50574-b085-4a44-82e6-e5cf20cb5f2a/v1/free/fn.jpg"
    )
    assert not uri.startswith("s3://")
    assert store._key_from_uri(uri) == (
        "jobs/d9a50574-b085-4a44-82e6-e5cf20cb5f2a/v1/free/fn.jpg"
    )


@pytest.mark.asyncio
async def test_s3_put_keeps_s3_uri_for_private_minio():
    store = _s3_store(
        endpoint_url="http://localhost:9000",
        bucket="bkt",
        region="us-east-1",
        addressing_style="path",
    )
    uri = await store.put_bytes("jobs/j1/hello.png", b"png", content_type="image/png")
    assert uri == "s3://bkt/jobs/j1/hello.png"
    assert await store.get_bytes(uri) == b"png"


def test_s3_presign_get_url_is_ephemeral_https():
    store = _s3_store(public_base_url="https://oss.helson-lin.cn")
    url = store.presign_get_url(
        "https://oss.helson-lin.cn/jobs/d9/v1/free/fn.jpg",
        expires_in=120,
    )
    assert url is not None
    assert url.startswith(
        "https://boombubble.oss-cn-shanghai.aliyuncs.com/jobs/d9/v1/free/fn.jpg?"
    )
    assert "OSSAccessKeyId=ak" in url
    assert "Signature=" in url
    assert "X-Amz-Signature=" not in url
    assert "oss.helson-lin.cn" not in url


def test_oss_v1_presign_matches_aliyun_string_to_sign():
    url = storage_base.oss_v1_presigned_get_url(
        access_key="ak",
        secret_key="sk",
        bucket="boombubble",
        key="jobs/fn.jpg",
        expires_at=1700000000,
        base_url="https://boombubble.oss-cn-shanghai.aliyuncs.com",
    )
    assert url.startswith(
        "https://boombubble.oss-cn-shanghai.aliyuncs.com/jobs/fn.jpg?"
    )
    assert "Expires=1700000000" in url
    import base64
    import hashlib
    import hmac
    from urllib.parse import parse_qs, urlparse

    expected = base64.b64encode(
        hmac.new(
            b"sk",
            b"GET\n\n\n1700000000\n/boombubble/jobs/fn.jpg",
            hashlib.sha1,
        ).digest()
    ).decode("ascii")
    assert parse_qs(urlparse(url).query)["Signature"] == [expected]


def test_object_key_from_public_and_legacy_uris():
    key = storage_base.object_key_from_uri(
        "https://boombubble.oss-cn-shanghai.aliyuncs.com/jobs/j1/hello.png",
        bucket="boombubble",
        endpoint_url="https://oss-cn-shanghai.aliyuncs.com",
    )
    assert key == "jobs/j1/hello.png"
    assert (
        storage_base.object_key_from_uri(
            "s3://boombubble/jobs/j1/hello.png",
            bucket="boombubble",
        )
        == "jobs/j1/hello.png"
    )
    assert (
        storage_base.object_key_from_uri(
            "http://localhost:9000/bkt/jobs/j1/hello.png",
            bucket="bkt",
            endpoint_url="http://localhost:9000",
        )
        == "jobs/j1/hello.png"
    )
    assert (
        storage_base.object_key_from_uri(
            "https://media.example.com/jobs/j1/hello.png",
            bucket="r2bkt",
            public_base_url="https://media.example.com",
        )
        == "jobs/j1/hello.png"
    )


def test_parse_range_header_variants():
    parse = storage_base.parse_range_header
    assert parse(None) is None
    assert parse("bytes=abc") is None
    assert parse("items=0-5") is None
    assert parse("bytes=0-99") == (0, 99)
    assert parse("bytes=100-") == (100, None)
    assert parse("bytes=-200") == (None, 200)
    assert parse("bytes=5-2") is None


def test_local_open_stream_full_object(tmp_path):
    store = LocalStorage(tmp_path)
    uri = store._uri("jobs/j1/data.bin")
    tmp_path.joinpath("jobs/j1").mkdir(parents=True, exist_ok=True)
    tmp_path.joinpath("jobs/j1/data.bin").write_bytes(bytes(range(256)) * 4)

    stream = store.open_stream(uri)
    assert stream.status == 200
    assert stream.total_size == 1024
    assert stream.length == 1024
    assert b"".join(stream.chunks) == bytes(range(256)) * 4


def test_local_open_stream_range_slices_without_loading_whole_file(tmp_path):
    store = LocalStorage(tmp_path)
    payload = bytes(range(256)) * 4
    tmp_path.joinpath("jobs/j1").mkdir(parents=True, exist_ok=True)
    tmp_path.joinpath("jobs/j1/data.bin").write_bytes(payload)
    uri = store._uri("jobs/j1/data.bin")

    mid = store.open_stream(uri, start=100, end=199)
    assert mid.status == 206
    assert (mid.start, mid.end) == (100, 199)
    assert mid.length == 100
    assert b"".join(mid.chunks) == payload[100:200]

    tail = store.open_stream(uri, start=None, end=10)
    assert tail.status == 206
    assert b"".join(tail.chunks) == payload[-10:]

    open_ended = store.open_stream(uri, start=1020, end=None)
    assert b"".join(open_ended.chunks) == payload[1020:]

    import pytest as _pytest

    with _pytest.raises(ValueError, match="not satisfiable"):
        store.open_stream(uri, start=9999, end=None)


def test_s3_open_stream_passes_range_and_reports_content_range():
    store = _s3_store()
    store._client.objects["jobs/j1/video.mp4"] = bytes(range(256))

    full = store.open_stream("s3://boombubble/jobs/j1/video.mp4")
    assert full.status == 200
    assert full.total_size == 256
    assert b"".join(full.chunks) == bytes(range(256))

    ranged = store.open_stream("s3://boombubble/jobs/j1/video.mp4", start=10, end=19)
    assert ranged.status == 206
    assert ranged.content_range == "bytes 10-19/256"
    assert ranged.etag == '"etag-123"'
    assert ranged.length == 10
    assert b"".join(ranged.chunks) == bytes(range(256))[10:20]


def test_local_open_stream_empty_object_reports_zero_length(tmp_path):
    store = LocalStorage(tmp_path)
    tmp_path.joinpath("empty.bin").write_bytes(b"")
    uri = store._uri("empty.bin")

    full = store.open_stream(uri)
    assert full.status == 200
    assert full.length == 0
    assert list(full.chunks) == []

    with pytest.raises(ValueError, match="not satisfiable"):
        store.open_stream(uri, start=0, end=None)


def test_s3_open_stream_empty_object_reports_zero_length():
    store = _s3_store()
    store._client.objects["jobs/empty.mp4"] = b""

    full = store.open_stream("s3://boombubble/jobs/empty.mp4")
    assert full.status == 200
    assert full.total_size == 0
    assert full.length == 0
    assert list(full.chunks) == []
