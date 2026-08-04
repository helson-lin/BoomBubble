import pytest

from boombuble.storage.base import LocalStorage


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
