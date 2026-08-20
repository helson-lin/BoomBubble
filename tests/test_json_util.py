import pytest

from boombuble.llm.json_util import extract_json_object, strip_think_content


def test_extract_plain_json():
    assert extract_json_object('{"a": 1}') == {"a": 1}


def test_extract_fenced_json():
    text = """here you go
```json
{"hooks": ["hi"]}
```
"""
    assert extract_json_object(text)["hooks"] == ["hi"]


def test_extract_embedded():
    text = 'prefix {"x": true} suffix'
    assert extract_json_object(text)["x"] is True


def test_strip_think_content_keeps_final_copy():
    text = (
        "<think>先列大纲，再写对白，这段不该进节点。</think>\n"
        "第一场：清晨的巷口，两人擦肩而过。"
    )
    assert strip_think_content(text) == "第一场：清晨的巷口，两人擦肩而过。"


def test_strip_think_content_drops_unclosed_reasoning():
    text = "<think>还在推理，没有最终文本"
    assert strip_think_content(text) == ""


def test_extract_strips_think_and_trailing_comma():
    text = """
    <think>planning…</think>
    ```json
    {"action": "respond", "summary": "ok", "message": "done",}
    ```
    """
    assert extract_json_object(text)["action"] == "respond"


def test_extract_nested_object_ignores_trailing_brace_in_prose():
    text = 'note: use } carefully\n{"a": {"b": 1}}\nmore } prose'
    assert extract_json_object(text) == {"a": {"b": 1}}


def test_extract_empty_raises():
    with pytest.raises(ValueError, match="empty"):
        extract_json_object("   ")


def test_extract_invalid_raises_with_preview():
    with pytest.raises(ValueError, match="content_preview|no JSON|invalid JSON"):
        extract_json_object("not json at all {{{ broken")
