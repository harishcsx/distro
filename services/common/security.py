"""Password hashing (Argon2), JWT access/refresh tokens and RBAC helpers.

Tokens carry the issuing node as ``iss``; every service accepts only tokens it
issued itself, signed with its own secret. A Hospital A token is therefore
useless at Hospital B or at the aggregator.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from passlib.context import CryptContext

pwd = CryptContext(schemes=["argon2"], deprecated="auto")

ROLES = ("platform_admin", "hospital_admin", "doctor", "researcher")
ACCESS_TTL = 15 * 60
REFRESH_TTL = 8 * 3600


def hash_password(p: str) -> str:
    return pwd.hash(p)


def verify_password(p: str, h: str) -> bool:
    try:
        return pwd.verify(p, h)
    except Exception:  # noqa: BLE001
        return False


def hash_api_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def new_api_key() -> str:
    return "rfk_" + secrets.token_urlsafe(32)


def keys_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a, b)


@dataclass
class Principal:
    username: str
    role: str
    node_id: str
    display_name: str = ""


class TokenService:
    def __init__(self, secret: str, issuer: str):
        if len(secret) < 16:
            raise ValueError("JWT secret must be at least 16 characters")
        self.secret = secret
        self.issuer = issuer

    def _encode(self, p: Principal, kind: str, ttl: int) -> str:
        now = int(time.time())
        return jwt.encode(
            {
                "sub": p.username,
                "role": p.role,
                "node": p.node_id,
                "name": p.display_name,
                "iss": self.issuer,
                "typ": kind,
                "iat": now,
                "exp": now + ttl,
                "jti": secrets.token_hex(8),
            },
            self.secret,
            algorithm="HS256",
        )

    def issue(self, p: Principal) -> dict:
        return {
            "access_token": self._encode(p, "access", ACCESS_TTL),
            "refresh_token": self._encode(p, "refresh", REFRESH_TTL),
            "token_type": "bearer",
            "expires_in": ACCESS_TTL,
        }

    def decode(self, token: str, kind: str = "access") -> Principal:
        try:
            data = jwt.decode(token, self.secret, algorithms=["HS256"], issuer=self.issuer)
        except JWTError as exc:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token") from exc
        if data.get("typ") != kind or data.get("node") != self.issuer:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token not valid for this node")
        return Principal(data["sub"], data["role"], data["node"], data.get("name", ""))


bearer = HTTPBearer(auto_error=False)


def make_auth_deps(tokens_getter: Callable[[], TokenService]):
    def current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> Principal:
        if creds is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
        return tokens_getter().decode(creds.credentials)

    def require(*roles: str):
        def dep(user: Principal = Depends(current_user)) -> Principal:
            if user.role not in roles:
                raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires role: {', '.join(roles)}")
            return user

        return dep

    return current_user, require
