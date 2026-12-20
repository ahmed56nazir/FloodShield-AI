"""
Safe CLI utility to provision the first FloodShield AI administrator account.

Usage (interactive - recommended):
    .venv\\Scripts\\python.exe -m backend.scripts.create_admin

Usage (non-interactive via environment variables):
    FLOODSHIELD_ADMIN_USERNAME=admin
    FLOODSHIELD_ADMIN_FULL_NAME="Lead Coordinator"
    FLOODSHIELD_ADMIN_PASSWORD="<strong-password>"
    FLOODSHIELD_ADMIN_ROLE=super_admin
    .venv\\Scripts\\python.exe -m backend.scripts.create_admin
"""

import getpass
import os
import sys

from backend.core.security import (
    VALID_ROLES,
    hash_password,
    validate_password_strength,
)
from backend.database.db import db_session, initialize_database, record_audit_log, utc_now_iso


def main() -> int:
    initialize_database()

    username = os.getenv("FLOODSHIELD_ADMIN_USERNAME", "").strip()
    if not username:
        username = input("Admin username: ").strip()
    if len(username) < 3:
        print("Error: Username must be at least 3 characters.", file=sys.stderr)
        return 1

    full_name = os.getenv("FLOODSHIELD_ADMIN_FULL_NAME", "").strip()
    if not full_name:
        full_name = input("Full name: ").strip()
    if len(full_name) < 2:
        print("Error: Full name must be at least 2 characters.", file=sys.stderr)
        return 1

    email = os.getenv("FLOODSHIELD_ADMIN_EMAIL", "").strip() or None
    if email is None and sys.stdin.isatty() and not os.getenv("FLOODSHIELD_ADMIN_PASSWORD"):
        raw_email = input("Email (optional): ").strip()
        email = raw_email or None

    role = os.getenv("FLOODSHIELD_ADMIN_ROLE", "super_admin").strip()
    if role not in VALID_ROLES:
        print(f"Error: Role must be one of {', '.join(VALID_ROLES)}.", file=sys.stderr)
        return 1

    password = os.getenv("FLOODSHIELD_ADMIN_PASSWORD", "")
    if not password:
        password = getpass.getpass("Password (min 10 chars, upper, lower, digit): ")
        confirm = getpass.getpass("Confirm password: ")
        if password != confirm:
            print("Error: Passwords do not match.", file=sys.stderr)
            return 1

    pw_error = validate_password_strength(password)
    if pw_error:
        print(f"Error: {pw_error}", file=sys.stderr)
        return 1

    now = utc_now_iso()
    password_hash = hash_password(password)

    with db_session() as conn:
        existing = conn.execute(
            "SELECT user_id FROM users WHERE username = ?",
            (username,),
        ).fetchone()
        if existing:
            print(f"Error: User '{username}' already exists. Refusing to overwrite.", file=sys.stderr)
            return 1

        cursor = conn.execute(
            """
            INSERT INTO users (username, full_name, email, password_hash, role, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (username, full_name, email, password_hash, role, now, now),
        )
        new_id = cursor.lastrowid

    record_audit_log(
        actor_username="cli_bootstrap",
        actor_role="system",
        action="admin_bootstrapped",
        resource_type="user",
        resource_id=str(new_id),
        details={"username": username, "role": role},
    )

    print(f"Success: Created administrator '{username}' with role '{role}' (user_id={new_id}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
