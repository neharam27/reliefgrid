"""HMAC signatures over the raw webhook body."""

import hashlib
import hmac

SIGNATURE_HEADER = "X-ReliefGrid-Signature"
_PREFIX = "sha256="


def sign(body: bytes, secret: str) -> str:
    return _PREFIX + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def verify(body: bytes, signature: str | None, secret: str) -> bool:
    if not signature or not signature.isascii():
        return False
    return hmac.compare_digest(sign(body, secret), signature)
