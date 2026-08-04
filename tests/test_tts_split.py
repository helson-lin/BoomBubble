from boombuble.tts.tencent import _merge_wav_bytes, _split_text


def test_split_short():
    assert _split_text("你好世界") == ["你好世界"]


def test_split_long_sentences():
    text = "第一句内容。" * 20
    parts = _split_text(text, max_chars=40)
    assert len(parts) > 1
    assert all(len(p) <= 40 for p in parts)
    assert "第一句内容" in "".join(parts)


def test_merge_wav_roundtrip():
    import io
    import wave

    def make_wav(nframes: int = 100) -> bytes:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(b"\x00\x00" * nframes)
        return buf.getvalue()

    a = make_wav(50)
    b = make_wav(70)
    merged = _merge_wav_bytes([a, b])
    with wave.open(io.BytesIO(merged), "rb") as wf:
        assert wf.getnframes() == 120
