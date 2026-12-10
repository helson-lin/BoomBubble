import pytest

from boombuble.api.routes_uploads import (
    _attachment_kind,
    _upload_kind,
    _validate_document,
    _verify_audio_header,
    _verify_video_header,
)


def test_upload_kind_accepts_supported_canvas_media():
    assert _upload_kind("photo.png", "image/png") == "image"
    assert _upload_kind("clip.mp4", "video/mp4") == "video"
    assert _upload_kind("clip.mov", "") == "video"
    assert _upload_kind("voice.mp3", "audio/mpeg") == "audio"
    assert _upload_kind("notes.txt", "text/plain") is None


def test_video_header_rejects_renamed_non_video_files():
    assert _verify_video_header(b"\x00\x00\x00\x18ftypisom", ".mp4") is True
    assert _verify_video_header(b"\x1a\x45\xdf\xa3webm", ".webm") is True
    assert _verify_video_header(b"not a real video", ".mp4") is False
    assert _verify_video_header(b"not a real video", ".webm") is False


def test_audio_header_rejects_renamed_non_audio_files():
    assert _verify_audio_header(b"ID3fake mp3", ".mp3") is True
    assert _verify_audio_header(b"RIFFxxxxWAVEfmt ", ".wav") is True
    assert _verify_audio_header(b"not audio", ".mp3") is False


def test_agent_attachment_kind_accepts_images_and_documents():
    assert _attachment_kind("photo.webp", "image/webp") == "image"
    assert _attachment_kind("brief.pdf", "application/pdf") == "document"
    assert _attachment_kind("notes.md", "text/markdown") == "document"
    assert _attachment_kind("page.html", "text/html") == "document"
    assert _attachment_kind("clip.mp4", "video/mp4") is None


def test_document_validation_checks_pdf_signature_and_text_encoding():
    assert _validate_document(b"%PDF-1.7\n", "brief.pdf", "application/pdf") == (
        "application/pdf"
    )
    assert _validate_document("产品说明".encode(), "brief.md", "text/markdown") == (
        "text/markdown"
    )
    with pytest.raises(ValueError, match="invalid PDF"):
        _validate_document(b"not a pdf", "brief.pdf", "application/pdf")
