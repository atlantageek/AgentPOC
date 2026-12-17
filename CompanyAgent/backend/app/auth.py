"""Password authentication for the local CompanyAgent user store."""

import base64
import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass
from uuid import UUID

from fastapi import Header, HTTPException

from .config import settings
from .db import admin_connection

_ITERATIONS = 310_000
_TOKEN_TTL = 60 * 60 * 24 * 7
GLOBAL_ADMIN_ID = UUID("00000000-0000-0000-0000-000000000001")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _ITERATIONS)
    return f"pbkdf2_sha256${_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, iterations, salt, expected = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iterations))
        return hmac.compare_digest(actual.hex(), expected)
    except (ValueError, TypeError):
        return False


def create_token(user_id: UUID) -> str:
    payload = f"{user_id}:{int(time.time()) + _TOKEN_TTL}".encode()
    signature = hmac.new(settings.auth_secret.encode(), payload, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(payload + b"." + signature).decode().rstrip("=")


def user_id_from_token(token: str) -> UUID:
    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        payload, signature = raw.rsplit(b".", 1)
        expected = hmac.new(settings.auth_secret.encode(), payload, hashlib.sha256).digest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError
        user_text, expiry = payload.decode().rsplit(":", 1)
        if int(expiry) < time.time():
            raise ValueError
        return UUID(user_text)
    except (ValueError, TypeError, UnicodeDecodeError):
        raise HTTPException(status_code=401, detail="Invalid or expired session")


@dataclass(frozen=True)
class TenantAdmin:
    user_id: UUID
    tenant_id: UUID | None


def current_user_id(authorization: str | None = Header(default=None)) -> UUID:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Bearer token is required")
    user_id = user_id_from_token(authorization[7:].strip())
    if user_id == GLOBAL_ADMIN_ID:
        return user_id
    with admin_connection() as conn:
        row = conn.execute("select id from users where id = %s and disabled_at is null", (user_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=401, detail="User not found or disabled")
    return user_id


def require_tenant_admin(authorization: str | None = Header(default=None)) -> TenantAdmin:
    user_id = current_user_id(authorization)
    if user_id == GLOBAL_ADMIN_ID:
        return TenantAdmin(user_id=user_id, tenant_id=None)
    with admin_connection() as conn:
        row = conn.execute(
            "select tenant_id from users where id = %s and is_tenant_admin and disabled_at is null",
            (user_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=403, detail="Tenant administrator permission is required")
    return TenantAdmin(user_id=user_id, tenant_id=row[0])
