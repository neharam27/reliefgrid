"""Access tokens are short-lived JWTs. Refresh tokens are random strings stored hashed."""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt

from app.config import Settings
from app.errors import UnauthorizedError

ALGORITHM = "HS256"
_INVALID = "Invalid or expired token."


def create_access_token(user_id: uuid.UUID, settings: Settings) -> str:
    now = datetime.now(UTC)
    claims = {
        "sub": str(user_id),
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_ttl_minutes),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(claims, settings.jwt_secret.get_secret_value(), algorithm=ALGORITHM)


def decode_access_token(token: str, settings: Settings) -> uuid.UUID:
    """Returns the user id. The role is read from the database, so changes apply at once."""
    return decode_access_claims(token, settings)[0]


def decode_access_claims(token: str, settings: Settings) -> tuple[uuid.UUID, float]:
    """The user id, and when the token expires as a Unix time."""
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[ALGORITHM],
            options={"require": ["sub", "type", "exp"]},
        )
        if claims["type"] != "access":
            raise UnauthorizedError(_INVALID)
        return uuid.UUID(claims["sub"]), float(claims["exp"])
    except (jwt.InvalidTokenError, ValueError) as error:
        raise UnauthorizedError(_INVALID) from error


def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_refresh_token(token: str) -> str:
    # The token is high-entropy, so a fast hash is enough.
    return hashlib.sha256(token.encode()).hexdigest()
