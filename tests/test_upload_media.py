from boombuble.api.routes_uploads import _upload_kind, _verify_video_header


def test_upload_kind_accepts_supported_canvas_media():
    assert _upload_kind("photo.png", "image/png") == "image"
    assert _upload_kind("clip.mp4", "video/mp4") == "video"
    assert _upload_kind("clip.mov", "") == "video"
    assert _upload_kind("notes.txt", "text/plain") is None


def test_video_header_rejects_renamed_non_video_files():
    assert _verify_video_header(b"\x00\x00\x00\x18ftypisom", ".mp4") is True
    assert _verify_video_header(b"\x1a\x45\xdf\xa3webm", ".webm") is True
    assert _verify_video_header(b"not a real video", ".mp4") is False
    assert _verify_video_header(b"not a real video", ".webm") is False
