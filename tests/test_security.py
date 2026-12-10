from boombuble.security import hash_password, verify_password


def test_password_hash_is_salted_and_verifies():
    first = hash_password("correct horse battery staple")
    second = hash_password("correct horse battery staple")

    assert first != second
    assert verify_password("correct horse battery staple", first)
    assert not verify_password("wrong password", first)


def test_malformed_password_hash_is_rejected():
    assert not verify_password("anything", "not-a-password-hash")
