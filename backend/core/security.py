import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Callable

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.core.config import (
    get_rate_limit_max_attempts,
    get_rate_limit_window_seconds,
    get_session_ttl_minutes,
)
from backend.database.db import db_session, utc_now_iso

_password_hasher = PasswordHasher()
# Precomputed dummy hash to equalize timing when username does not exist.
_DUMMY_HASH = _password_hasher.hash("dummy-timing-equalizer-not-a-real-password!")

bearer_scheme = HTTPBearer(auto_error=False)

# ------------------------------------------------------------------
# ROLES & PERMISSIONS (RBAC)
# ------------------------------------------------------------------

ROLE_LABELS = {
    "super_admin": "Super Admin",
    "disaster_admin": "Disaster Management Admin",
    "response_coordinator": "Response Coordinator",
    "readonly_analyst": "Read-Only Analyst",
}

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "super_admin": {
        "view_dashboard",
        "view_incidents",
        "run_triage",
        "update_incident_status",
        "add_internal_notes",
        "add_public_updates",
        "view_resources",
        "manage_resources",
        "recommend_resources",
        "approve_resources",
        "verify_response",
        "run_replan",
        "view_historical_data",
        "view_audit_logs",
        "manage_users",
    },
    "disaster_admin": {
        "view_dashboard",
        "view_incidents",
        "run_triage",
        "update_incident_status",
        "add_internal_notes",
        "add_public_updates",
        "view_resources",
        "manage_resources",
        "recommend_resources",
        "approve_resources",
        "verify_response",
        "run_replan",
        "view_historical_data",
        "view_audit_logs",
    },
    "response_coordinator": {
        "view_dashboard",
        "view_incidents",
        "run_triage",
        "update_incident_status",
        "add_internal_notes",
        "add_public_updates",
        "view_resources",
        "recommend_resources",
        "verify_response",
        "run_replan",
        "view_historical_data",
    },
    "readonly_analyst": {
        "view_dashboard",
        "view_incidents",
        "view_resources",
        "view_historical_data",
    },
}

VALID_ROLES = tuple(ROLE_PERMISSIONS.keys())


def get_permissions_for_role(role: str) -> list[str]:
    return sorted(ROLE_PERMISSIONS.get(role, set()))


def has_permission(role: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, set())


# ------------------------------------------------------------------
# PASSWORD & TOKEN HELPERS
# ------------------------------------------------------------------

def validate_password_strength(password: str) -> str | None:
    if len(password) < 10:
        return "Password must be at least 10 characters long."
    if not any(ch.isupper() for ch in password):
        return "Password must contain at least one uppercase letter."
    if not any(ch.islower() for ch in password):
        return "Password must contain at least one lowercase letter."
    if not any(ch.isdigit() for ch in password):
        return "Password must contain at least one digit."
    return None


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError, VerificationError):
        return False


def verify_dummy_password(password: str) -> None:
    try:
        _password_hasher.verify(_DUMMY_HASH, password)
    except (VerifyMismatchError, InvalidHashError, VerificationError):
        pass


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def verify_token_hash(provided_token: str, stored_hash: str) -> bool:
    if not provided_token or not stored_hash:
        return False
    return hmac.compare_digest(hash_token(provided_token), stored_hash)


def generate_session_token() -> str:
    return secrets.token_urlsafe(32)


def generate_tracking_token() -> str:
    # 18 random bytes -> 24 URL-safe characters (~144 bits of entropy).
    return secrets.token_urlsafe(18)


def get_client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


# ------------------------------------------------------------------
# LOGIN RATE LIMITING (DB-backed)
# ------------------------------------------------------------------

def is_login_rate_limited(identifier: str, ip_address: str) -> bool:
    max_attempts = get_rate_limit_max_attempts()
    window_seconds = get_rate_limit_window_seconds()
    cutoff = (datetime.now(timezone.utc) - timedelta(seconds=window_seconds)).isoformat()
    norm_id = identifier.strip().lower()

    with db_session() as conn:
        user_ip_failures = conn.execute(
            """
            SELECT COUNT(*) AS cnt FROM login_attempts
            WHERE identifier = ? AND ip_address = ? AND success = 0 AND attempted_at >= ?
            """,
            (norm_id, ip_address, cutoff),
        ).fetchone()["cnt"]

        ip_failures = conn.execute(
            """
            SELECT COUNT(*) AS cnt FROM login_attempts
            WHERE ip_address = ? AND success = 0 AND attempted_at >= ?
            """,
            (ip_address, cutoff),
        ).fetchone()["cnt"]

    return user_ip_failures >= max_attempts or ip_failures >= max_attempts * 3


def record_login_attempt(identifier: str, ip_address: str, success: bool) -> None:
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO login_attempts (identifier, ip_address, success, attempted_at)
            VALUES (?, ?, ?, ?)
            """,
            (identifier.strip().lower(), ip_address, 1 if success else 0, utc_now_iso()),
        )


# ------------------------------------------------------------------
# SESSION MANAGEMENT
# ------------------------------------------------------------------

def create_session(user_id: int, ip_address: str, user_agent: str | None) -> tuple[str, str]:
    raw_token = generate_session_token()
    token_hash_val = hash_token(raw_token)
    now = datetime.now(timezone.utc)
    expires_at = (now + timedelta(minutes=get_session_ttl_minutes())).isoformat()

    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO sessions (user_id, token_hash, created_at, expires_at, ip_address, user_agent)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, token_hash_val, now.isoformat(), expires_at, ip_address, (user_agent or "")[:255]),
        )
        conn.execute(
            "UPDATE users SET last_login_at = ?, updated_at = ? WHERE user_id = ?",
            (now.isoformat(), now.isoformat(), user_id),
        )
    return raw_token, expires_at


def revoke_session_token(raw_token: str) -> bool:
    token_hash_val = hash_token(raw_token)
    with db_session() as conn:
        cursor = conn.execute(
            "UPDATE sessions SET revoked_at = ? WHERE token_hash = ? AND revoked_at IS NULL",
            (utc_now_iso(), token_hash_val),
        )
        return cursor.rowcount > 0


def revoke_all_user_sessions(user_id: int) -> None:
    with db_session() as conn:
        conn.execute(
            "UPDATE sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL",
            (utc_now_iso(), user_id),
        )


def resolve_session_user(raw_token: str) -> dict | None:
    if not raw_token:
        return None
    token_hash_val = hash_token(raw_token)
    now_iso = utc_now_iso()

    with db_session() as conn:
        row = conn.execute(
            """
            SELECT
                s.session_id,
                s.expires_at,
                s.revoked_at,
                u.user_id,
                u.username,
                u.full_name,
                u.email,
                u.role,
                u.is_active
            FROM sessions s
            JOIN users u ON u.user_id = s.user_id
            WHERE s.token_hash = ?
            """,
            (token_hash_val,),
        ).fetchone()

    if row is None:
        return None
    if row["revoked_at"] is not None:
        return None
    if not row["is_active"]:
        return None
    if row["expires_at"] <= now_iso:
        return None

    return {
        "session_id": row["session_id"],
        "user_id": row["user_id"],
        "username": row["username"],
        "full_name": row["full_name"],
        "email": row["email"],
        "role": row["role"],
        "role_label": ROLE_LABELS.get(row["role"], row["role"]),
        "permissions": get_permissions_for_role(row["role"]),
        "expires_at": row["expires_at"],
    }


# ------------------------------------------------------------------
# FASTAPI AUTHENTICATION & AUTHORIZATION DEPENDENCIES
# ------------------------------------------------------------------

def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = resolve_session_user(credentials.credentials)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session is invalid or has expired. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_permission(permission: str) -> Callable:
    def _dependency(current_user: dict = Depends(get_current_user)) -> dict:
        if not has_permission(current_user["role"], permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action.",
            )
        return current_user
    return _dependency


def require_roles(*roles: str) -> Callable:
    allowed = set(roles)

    def _dependency(current_user: dict = Depends(get_current_user)) -> dict:
        if current_user["role"] not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient role privileges for this action.",
            )
        return current_user
    return _dependency
