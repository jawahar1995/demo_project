"""Symmetric encryption helpers for project secrets (passwords, bearer tokens).

Reads `AUTH_ENCRYPTION_KEY` from /app/backend/.env. If not set, ALL encrypted
values silently skip encryption (useful for tests). The Fernet key MUST be
exactly 32 url-safe base64-encoded bytes.
"""
from __future__ import annotations

import os
import logging
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

logger = logging.getLogger(__name__)

_TOKEN_PREFIX = "fernet1:"


def _fernet() -> Optional[Fernet]:
    key = os.environ.get("AUTH_ENCRYPTION_KEY")
    if not key:
        return None
    try:
        return Fernet(key.encode() if isinstance(key, str) else key)
    except Exception as e:
        logger.error("Invalid AUTH_ENCRYPTION_KEY: %s", e)
        return None


def encrypt_secret(plaintext: Optional[str]) -> str:
    """Encrypt a string. Returns '' for empty input.

    In production (GREENLIGHT_ENV=production) missing AUTH_ENCRYPTION_KEY
    raises — never store project secrets in plaintext."""
    if not plaintext:
        return ""
    f = _fernet()
    if not f:
        from url_validation import is_production_env
        if is_production_env():
            raise RuntimeError(
                "AUTH_ENCRYPTION_KEY is required when GREENLIGHT_ENV=production",
            )
        logger.warning("AUTH_ENCRYPTION_KEY not set — storing secret in plaintext")
        return plaintext
    return _TOKEN_PREFIX + f.encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_secret(stored: Optional[str]) -> str:
    """Decrypt a stored secret. Falls back to plaintext if value lacks the prefix
    (covers legacy / unencrypted values)."""
    if not stored:
        return ""
    if not stored.startswith(_TOKEN_PREFIX):
        return stored  # legacy plaintext
    f = _fernet()
    if not f:
        return ""
    try:
        return f.decrypt(stored[len(_TOKEN_PREFIX):].encode("ascii")).decode("utf-8")
    except InvalidToken:
        logger.error("Failed to decrypt secret — wrong key?")
        return ""


def mask_secret(stored: Optional[str]) -> str:
    """User-facing mask. Doesn't decrypt — just shows whether something is set."""
    if not stored:
        return ""
    return "•••set"
