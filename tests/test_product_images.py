from boombuble.media.product_images import pick_refs_for_shot


def test_pick_refs_single():
    refs = [{"data_uri": "data:image/jpeg;base64,aaa", "source": "a", "mime": "image/jpeg"}]
    assert pick_refs_for_shot(refs, 0) == ["data:image/jpeg;base64,aaa"]


def test_pick_refs_rotate():
    refs = [
        {"data_uri": "a", "source": "1", "mime": "image/jpeg"},
        {"data_uri": "b", "source": "2", "mime": "image/jpeg"},
    ]
    r0 = pick_refs_for_shot(refs, 0)
    assert r0[0] == "a"
    assert "a" in r0
    r1 = pick_refs_for_shot(refs, 1)
    assert r1[0] == "b"
