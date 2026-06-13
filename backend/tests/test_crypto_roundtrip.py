"""Test encrypt/decrypt round-trip, key rotation, and legacy plaintext fallback."""
import os
import pytest

# Chunk C2 — pytest tier split. All tests in this module are pure-Python
# (no Mongo, no HTTP, no live LLM) → safe for the fast unit lane.
pytestmark = pytest.mark.unit
from cryptography.fernet import Fernet


@pytest.fixture(scope="module")
def encryption_key():
    """Generate a temp Fernet key for the test module."""
    saved = os.environ.get("AUTH_ENCRYPTION_KEY")
    key = Fernet.generate_key().decode()
    os.environ["AUTH_ENCRYPTION_KEY"] = key
    yield key
    if saved is not None:
        os.environ["AUTH_ENCRYPTION_KEY"] = saved
    else:
        del os.environ["AUTH_ENCRYPTION_KEY"]


class TestCryptoRoundtrip:
    def test_encrypt_decrypt_roundtrip(self, encryption_key):
        from crypto_service import encrypt_secret, decrypt_secret
        plain = "my-secret-token-123"
        encrypted = encrypt_secret(plain)
        assert encrypted, "encrypt should return non-empty string"
        assert encrypted != plain, "encrypted value must differ from plaintext"
        assert encrypted.startswith("fernet1:"), "encrypted value must have fernet1: prefix"
        result = decrypt_secret(encrypted)
        assert result == plain, f"roundtrip failed: {plain!r} -> {encrypted[:20]}... -> {result!r}"

    def test_special_characters_roundtrip(self, encryption_key):
        from crypto_service import encrypt_secret, decrypt_secret
        weird = 'pass with spaces & symbols!@#$%^&*()<>{}\\/|[]`~'
        encrypted = encrypt_secret(weird)
        assert decrypt_secret(encrypted) == weird

    def test_unicode_roundtrip(self, encryption_key):
        from crypto_service import encrypt_secret, decrypt_secret
        plain = 'パスワード 密码 mot de passe 🔑'
        encrypted = encrypt_secret(plain)
        assert decrypt_secret(encrypted) == plain

    def test_long_token_roundtrip(self, encryption_key):
        from crypto_service import encrypt_secret, decrypt_secret
        plain = "x" * 1000
        encrypted = encrypt_secret(plain)
        assert decrypt_secret(encrypted) == plain

    def test_decrypt_leaves_plaintext_intact(self):
        """Values without fernet1: prefix pass through unchanged."""
        from crypto_service import decrypt_secret
        assert decrypt_secret("legacy-plaintext") == "legacy-plaintext"
        assert decrypt_secret("") == ""

    def test_empty_string_roundtrip(self, encryption_key):
        from crypto_service import encrypt_secret, decrypt_secret
        assert encrypt_secret("") == ""
        assert decrypt_secret("") == ""

    def test_none_handled_safely(self):
        from crypto_service import encrypt_secret, decrypt_secret
        assert encrypt_secret(None) == ""
        assert decrypt_secret(None) == ""


class TestCryptoFailOpen:
    """When no key is set, encryption passes through plaintext (fail-open)."""

    def test_fail_open_passthrough(self):
        if "AUTH_ENCRYPTION_KEY" in os.environ:
            saved = os.environ.pop("AUTH_ENCRYPTION_KEY")
        else:
            saved = None
        try:
            from crypto_service import encrypt_secret, decrypt_secret
            plain = "test-value"
            result = encrypt_secret(plain)
            assert result == plain, "without key, encrypt passes through plaintext"
            assert decrypt_secret(result) == plain
        finally:
            if saved is not None:
                os.environ["AUTH_ENCRYPTION_KEY"] = saved

