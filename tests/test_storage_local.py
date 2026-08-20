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
