import pytest

from tenant_reports import security


def test_hash_round_trip():
    stored = security.hash_password("a-long-password", iterations=1_000)
    assert security.verify_password("a-long-password", stored)


def test_wrong_password_is_rejected():
    stored = security.hash_password("a-long-password", iterations=1_000)
    assert not security.verify_password("a-long-passworD", stored)


def test_same_password_gets_different_salt():
    a = security.hash_password("same-password-123", iterations=1_000)
    b = security.hash_password("same-password-123", iterations=1_000)
    assert a != b


def test_plaintext_never_appears_in_hash():
    assert "plain-secret-value" not in security.hash_password("plain-secret-value", 1_000)


@pytest.mark.parametrize(
    "stored",
    ["", "garbage", "md5$1$00$00", "pbkdf2_sha256$x$00$00", "pbkdf2_sha256$1000$zz$00"],
)
def test_malformed_hash_fails_closed(stored):
    assert security.verify_password("anything", stored) is False


def test_tokens_are_unique_and_only_digest_is_kept():
    raw1, hash1 = security.new_token()
    raw2, hash2 = security.new_token()
    assert raw1 != raw2 and hash1 != hash2
    assert security.digest(raw1) == hash1
    assert raw1 not in hash1
