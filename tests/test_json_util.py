from boombuble.llm.json_util import extract_json_object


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
