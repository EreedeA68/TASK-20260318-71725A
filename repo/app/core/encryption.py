"""Field-level encryption for sensitive data at rest.

Uses Fernet symmetric encryption (AES-128-CBC) backed by the application SECRET_KEY.
Encrypted values are stored as base64-encoded strings prefixed with 'enc::' to
distinguish them from plaintext during migration.
"""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings

_ENCRYPTED_PREFIX = "enc::"


def _derive_fernet_key(secret: str) -> bytes:
    """Derive a 32-byte Fernet key from the application secret."""
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


_fernet = Fernet(_derive_fernet_key(settings.SECRET_KEY))


def encrypt_value(plaintext: str) -> str:
    """Encrypt a plaintext string. Returns prefixed ciphertext."""
    if not plaintext:
        return plaintext
    token = _fernet.encrypt(plaintext.encode("utf-8"))
    return _ENCRYPTED_PREFIX + token.decode("utf-8")


def decrypt_value(stored: str) -> str:
    """Decrypt a stored value. Returns plaintext; passes through non-encrypted values."""
    if not stored or not stored.startswith(_ENCRYPTED_PREFIX):
        return stored
    token = stored[len(_ENCRYPTED_PREFIX):]
    try:
        return _fernet.decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return stored
