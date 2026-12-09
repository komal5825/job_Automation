"""Verify Supabase Auth access tokens.

Supabase issues the JWT; this backend never handles passwords. Two modes:
- HS256 with the legacy project JWT secret (SUPABASE_JWT_SECRET), or
- asymmetric keys fetched from the project's JWKS endpoint (default for new projects).
"""
from dataclasses import dataclass
from functools import lru_cache
import uuid

import jwt

from app.core.config import get_settings


class AuthError(Exception):
    pass


@dataclass(frozen=True)
class AuthUser:
    id: uuid.UUID
    email: str | None


@lru_cache
def _jwks_client(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, cache_keys=True)


def decode_token(token: str) -> AuthUser:
    s = get_settings()
    try:
        if s.supabase_jwt_secret:
            claims = jwt.decode(token, s.supabase_jwt_secret, algorithms=["HS256"], audience=s.jwt_audience)
        elif s.supabase_url:
            client = _jwks_client(f"{s.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json")
            key = client.get_signing_key_from_jwt(token)
            claims = jwt.decode(token, key.key, algorithms=["RS256", "ES256"], audience=s.jwt_audience)
        else:
            raise AuthError("Auth is not configured: set SUPABASE_URL or SUPABASE_JWT_SECRET")
        return AuthUser(id=uuid.UUID(claims["sub"]), email=claims.get("email"))
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise AuthError("Invalid or expired token") from exc
