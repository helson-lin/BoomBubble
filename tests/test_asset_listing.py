from unittest.mock import Mock, patch

from boombuble.api.routes_uploads import _file_size
from boombuble.api.routes_uploads import _media_url


def test_file_size_degrades_for_uri_outside_local_storage_root():
    storage = Mock()
    storage.resolve_local_path.side_effect = ValueError(
        "storage URI is outside the configured local root"
    )

    with patch("boombuble.api.routes_uploads.get_storage", return_value=storage):
        assert _file_size("legacy://bucket/image.png") == 0


def test_file_size_degrades_when_local_file_cannot_be_statted():
    storage = Mock()
    path = Mock()
    path.is_file.side_effect = OSError("volume unavailable")
    storage.resolve_local_path.return_value = path

    with patch("boombuble.api.routes_uploads.get_storage", return_value=storage):
        assert _file_size("storage://uploads/image.png") == 0


def test_storage_key_from_public_object_url(monkeypatch):
    from boombuble.assets import storage_key
    from boombuble.config import Settings

    monkeypatch.setattr(
        "boombuble.assets.get_settings",
        lambda: Settings(
            storage_backend="s3",
            s3_endpoint_url="https://oss-cn-shanghai.aliyuncs.com",
            s3_bucket="boombubble",
            s3_region="cn-shanghai",
            storage_public_base_url="",
        ),
    )
    assert (
        storage_key("https://boombubble.oss-cn-shanghai.aliyuncs.com/jobs/j1/hello.png")
        == "jobs/j1/hello.png"
    )
    assert storage_key("s3://boombubble/jobs/j1/hello.png") == "jobs/j1/hello.png"


def test_media_url_proxies_private_oss_alias(monkeypatch):
    monkeypatch.setattr(
        "boombuble.api.routes_uploads.is_private_object_url",
        lambda uri: uri.startswith("https://oss.helson-lin.cn/"),
    )

    assert _media_url("https://oss.helson-lin.cn/jobs/j1/image.png") == (
        "/api/v1/media?uri=https%3A%2F%2Foss.helson-lin.cn%2Fjobs%2Fj1%2Fimage.png"
    )
    assert _media_url("https://cdn.example.com/jobs/j1/image.png") == (
        "https://cdn.example.com/jobs/j1/image.png"
    )
