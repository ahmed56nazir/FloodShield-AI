from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field, field_validator
from typing import Literal

from backend.core.security import (
    ROLE_LABELS,
    bearer_scheme,
    create_session,
    get_client_ip,
    get_current_user,
    get_permissions_for_role,
    hash_password,
    is_login_rate_limited,
    record_login_attempt,
    require_permission,
    revoke_all_user_sessions,
    revoke_session_token,
    validate_password_strength,
    verify_dummy_password,
    verify_password,
)
from backend.database.db import db_session, record_audit_log, utc_now_iso

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

RoleLiteral = Literal[
    "super_admin",
    "disaster_admin",
    "response_coordinator",
    "readonly_analyst",
]


class LoginRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=1, max_length=256)

    @field_validator("username")
    @classmethod
    def clean_username(cls, value: str) -> str:
        return value.strip()


class CreateUserRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")
    full_name: str = Field(min_length=2, max_length=100)
    email: str | None = Field(default=None, max_length=120)
    password: str = Field(min_length=10, max_length=256)
    role: RoleLiteral


class UpdateUserRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=100)
    email: str | None = Field(default=None, max_length=120)
    role: RoleLiteral | None = None
    is_active: bool | None = None
    new_password: str | None = Field(default=None, min_length=10, max_length=256)


@router.post("/login")
def login(payload: LoginRequest, request: Request):
    ip_address = get_client_ip(request)
    identifier = payload.username.strip().lower()

    if is_login_rate_limited(identifier, ip_address):
        record_audit_log(
            actor_username=identifier,
            action="login_rate_limited",
            resource_type="auth",
            ip_address=ip_address,
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please wait and try again later.",
        )

    with db_session() as conn:
        user_row = conn.execute(
            """
            SELECT user_id, username, full_name, email, password_hash, role, is_active
            FROM users
            WHERE username = ?
            """,
            (payload.username,),
        ).fetchone()

    if user_row is None:
        verify_dummy_password(payload.password)
        record_login_attempt(identifier, ip_address, success=False)
        record_audit_log(
            actor_username=identifier,
            action="login_failed",
            resource_type="auth",
            ip_address=ip_address,
            details="unknown_user",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    if not user_row["is_active"] or not verify_password(payload.password, user_row["password_hash"]):
        record_login_attempt(identifier, ip_address, success=False)
        record_audit_log(
            actor_username=user_row["username"],
            actor_user_id=user_row["user_id"],
            actor_role=user_row["role"],
            action="login_failed",
            resource_type="auth",
            ip_address=ip_address,
            details="inactive_or_bad_password",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    record_login_attempt(identifier, ip_address, success=True)
    token, expires_at = create_session(
        user_id=user_row["user_id"],
        ip_address=ip_address,
        user_agent=request.headers.get("user-agent"),
    )
    record_audit_log(
        actor_username=user_row["username"],
        actor_user_id=user_row["user_id"],
        actor_role=user_row["role"],
        action="login_success",
        resource_type="auth",
        ip_address=ip_address,
    )

    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": expires_at,
        "user": {
            "user_id": user_row["user_id"],
            "username": user_row["username"],
            "full_name": user_row["full_name"],
            "email": user_row["email"],
            "role": user_row["role"],
            "role_label": ROLE_LABELS.get(user_row["role"], user_row["role"]),
            "permissions": get_permissions_for_role(user_row["role"]),
        },
    }


@router.post("/logout")
def logout(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    current_user: dict = Depends(get_current_user),
):
    if credentials and credentials.credentials:
        revoke_session_token(credentials.credentials)

    record_audit_log(
        actor_username=current_user["username"],
        actor_user_id=current_user["user_id"],
        actor_role=current_user["role"],
        action="logout",
        resource_type="auth",
        ip_address=get_client_ip(request),
    )
    return {"message": "Signed out successfully."}


@router.get("/me")
def get_me(current_user: dict = Depends(get_current_user)):
    return {
        "user": {
            "user_id": current_user["user_id"],
            "username": current_user["username"],
            "full_name": current_user["full_name"],
            "email": current_user["email"],
            "role": current_user["role"],
            "role_label": current_user["role_label"],
            "permissions": current_user["permissions"],
            "expires_at": current_user["expires_at"],
        }
    }


@router.get("/users")
def list_users(current_user: dict = Depends(require_permission("manage_users"))):
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT user_id, username, full_name, email, role, is_active, created_at, last_login_at
            FROM users
            ORDER BY user_id ASC
            """
        ).fetchall()

    users = [
        {
            "user_id": row["user_id"],
            "username": row["username"],
            "full_name": row["full_name"],
            "email": row["email"],
            "role": row["role"],
            "role_label": ROLE_LABELS.get(row["role"], row["role"]),
            "is_active": bool(row["is_active"]),
            "created_at": row["created_at"],
            "last_login_at": row["last_login_at"],
        }
        for row in rows
    ]
    return {"users": users}


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_user(
    payload: CreateUserRequest,
    request: Request,
    current_user: dict = Depends(require_permission("manage_users")),
):
    pw_error = validate_password_strength(payload.password)
    if pw_error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=pw_error)

    now = utc_now_iso()
    password_hash = hash_password(payload.password)

    with db_session() as conn:
        existing = conn.execute(
            "SELECT user_id FROM users WHERE username = ?",
            (payload.username.strip(),),
        ).fetchone()
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Username is already in use.",
            )

        cursor = conn.execute(
            """
            INSERT INTO users (username, full_name, email, password_hash, role, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (
                payload.username.strip(),
                payload.full_name.strip(),
                payload.email.strip() if payload.email else None,
                password_hash,
                payload.role,
                now,
                now,
            ),
        )
        new_user_id = cursor.lastrowid

    record_audit_log(
        actor_username=current_user["username"],
        actor_user_id=current_user["user_id"],
        actor_role=current_user["role"],
        action="user_created",
        resource_type="user",
        resource_id=str(new_user_id),
        ip_address=get_client_ip(request),
        details={"username": payload.username.strip(), "role": payload.role},
    )

    return {
        "message": "User account created successfully.",
        "user": {
            "user_id": new_user_id,
            "username": payload.username.strip(),
            "full_name": payload.full_name.strip(),
            "email": payload.email.strip() if payload.email else None,
            "role": payload.role,
            "role_label": ROLE_LABELS.get(payload.role, payload.role),
            "is_active": True,
        },
    }


@router.patch("/users/{user_id}")
def update_user(
    user_id: int,
    payload: UpdateUserRequest,
    request: Request,
    current_user: dict = Depends(require_permission("manage_users")),
):
    if payload.new_password:
        pw_error = validate_password_strength(payload.new_password)
        if pw_error:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=pw_error)

    if user_id == current_user["user_id"] and payload.is_active is False:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot deactivate your own active account.",
        )

    with db_session() as conn:
        existing = conn.execute(
            "SELECT user_id, username, full_name, email, role, is_active FROM users WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if existing is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

        updates = []
        params = []
        if payload.full_name is not None:
            updates.append("full_name = ?")
            params.append(payload.full_name.strip())
        if payload.email is not None:
            updates.append("email = ?")
            params.append(payload.email.strip() or None)
        if payload.role is not None:
            updates.append("role = ?")
            params.append(payload.role)
        if payload.is_active is not None:
            updates.append("is_active = ?")
            params.append(1 if payload.is_active else 0)
        if payload.new_password is not None:
            updates.append("password_hash = ?")
            params.append(hash_password(payload.new_password))

        if not updates:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No changes provided.")

        updates.append("updated_at = ?")
        params.append(utc_now_iso())
        params.append(user_id)

        conn.execute(f"UPDATE users SET {', '.join(updates)} WHERE user_id = ?", tuple(params))

    # Revoke active sessions if account was deactivated or password/role changed.
    if payload.is_active is False or payload.new_password is not None or payload.role is not None:
        revoke_all_user_sessions(user_id)

    record_audit_log(
        actor_username=current_user["username"],
        actor_user_id=current_user["user_id"],
        actor_role=current_user["role"],
        action="user_updated",
        resource_type="user",
        resource_id=str(user_id),
        ip_address=get_client_ip(request),
        details={"role": payload.role, "is_active": payload.is_active, "password_reset": bool(payload.new_password)},
    )

    return {"message": "User account updated successfully."}
