import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from backend.core.config import get_db_path
from backend.database.migrations import run_migrations


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_connection() -> sqlite3.Connection:
    db_path = get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(db_path), timeout=10.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    try:
        connection.execute("PRAGMA journal_mode = WAL")
    except sqlite3.OperationalError:
        pass
    return connection


@contextmanager
def db_session():
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def initialize_database() -> None:
    with db_session() as connection:
        run_migrations(connection)
        _seed_simulated_resources_if_empty(connection)


SIMULATED_RESOURCE_SEED = [
    # Jacobabad, Sindh
    ("Rescue Boats", "Motorized Rescue Boat", "Sindh", "Jacobabad", 4, 4, "boats", "Available"),
    ("Rescue Teams", "District Rescue Squad", "Sindh", "Jacobabad", 3, 3, "teams", "Available"),
    ("Ambulances", "Emergency Ambulance Unit", "Sindh", "Jacobabad", 3, 3, "vehicles", "Available"),
    ("Medical Teams", "Mobile Medical Unit", "Sindh", "Jacobabad", 2, 2, "teams", "Available"),
    ("Food Supplies", "Family Ration Pack", "Sindh", "Jacobabad", 120, 120, "packs", "Available"),
    ("Drinking Water", "Clean Water Kit (20L)", "Sindh", "Jacobabad", 150, 150, "kits", "Available"),
    ("Temporary Shelters", "Relief Tent (6-person)", "Sindh", "Jacobabad", 35, 35, "tents", "Available"),
    ("Emergency Equipment", "Flood Response Gear Kit", "Sindh", "Jacobabad", 10, 10, "kits", "Available"),
    # Jaffarabad, Balochistan (preserved from original demo inventory)
    ("Rescue Boats", "Rescue Boat", "Balochistan", "Jaffarabad", 3, 3, "boats", "Available"),
    ("Medical Teams", "Medical Team", "Balochistan", "Jaffarabad", 2, 2, "teams", "Available"),
    ("Food Supplies", "Food Supply Package", "Balochistan", "Jaffarabad", 100, 100, "packs", "Available"),
    ("Emergency Equipment", "Priority Response Gear", "Balochistan", "Jaffarabad", 1, 1, "kits", "Limited"),
    # Rawalpindi, Punjab
    ("Rescue Boats", "Inflatable Rescue Boat", "Punjab", "Rawalpindi", 5, 5, "boats", "Available"),
    ("Rescue Teams", "Urban Flood Rescue Team", "Punjab", "Rawalpindi", 4, 4, "teams", "Available"),
    ("Ambulances", "Ambulance Unit", "Punjab", "Rawalpindi", 4, 4, "vehicles", "Available"),
    ("Medical Teams", "Field Medical Team", "Punjab", "Rawalpindi", 3, 3, "teams", "Available"),
    ("Food Supplies", "Emergency Food Box", "Punjab", "Rawalpindi", 200, 200, "boxes", "Available"),
    ("Drinking Water", "Water Purification Pack", "Punjab", "Rawalpindi", 180, 180, "packs", "Available"),
    ("Temporary Shelters", "Temporary Shelter Tent", "Punjab", "Rawalpindi", 40, 40, "tents", "Available"),
    ("Emergency Equipment", "Dewatering & Lighting Kit", "Punjab", "Rawalpindi", 8, 8, "kits", "Available"),
    # Bahawalpur, Punjab
    ("Rescue Boats", "Riverine Rescue Boat", "Punjab", "Bahawalpur", 2, 2, "boats", "Limited"),
    ("Rescue Teams", "Flood Evacuation Team", "Punjab", "Bahawalpur", 2, 2, "teams", "Available"),
    ("Food Supplies", "Dry Ration Pack", "Punjab", "Bahawalpur", 80, 80, "packs", "Available"),
    ("Drinking Water", "Clean Drinking Water Canister", "Punjab", "Bahawalpur", 60, 60, "canisters", "Available"),
    ("Temporary Shelters", "Relief Tent", "Punjab", "Bahawalpur", 15, 15, "tents", "Limited"),
    # Islamabad
    ("Rescue Teams", "Rapid Response Team", "Islamabad", "Islamabad", 3, 3, "teams", "Available"),
    ("Ambulances", "Emergency Ambulance", "Islamabad", "Islamabad", 5, 5, "vehicles", "Available"),
    ("Medical Teams", "Triage Medical Team", "Islamabad", "Islamabad", 3, 3, "teams", "Available"),
    ("Emergency Equipment", "Emergency Response Kit", "Islamabad", "Islamabad", 12, 12, "kits", "Available"),
]


def _seed_simulated_resources_if_empty(connection: sqlite3.Connection) -> None:
    count = connection.execute("SELECT COUNT(*) AS cnt FROM resources").fetchone()["cnt"]
    if count > 0:
        return
    now = utc_now_iso()
    for category, name, province, district, total_q, avail_q, unit, status in SIMULATED_RESOURCE_SEED:
        connection.execute(
            """
            INSERT INTO resources (
                category, name, province, district, total_quantity, available_quantity,
                unit, availability_status, inventory_source, notes, updated_by, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Simulated', ?, 'system_seed', ?, ?)
            """,
            (
                category,
                name,
                province,
                district,
                total_q,
                avail_q,
                unit,
                status,
                "Simulated demonstration inventory — not real-world stock.",
                now,
                now,
            ),
        )


def list_resources(
    province: str | None = None,
    district: str | None = None,
    category: str | None = None,
    inventory_source: str | None = None,
) -> list[dict]:
    clauses = []
    params = []
    if province:
        clauses.append("LOWER(province) = LOWER(?)")
        params.append(province.strip())
    if district:
        clauses.append("LOWER(district) = LOWER(?)")
        params.append(district.strip())
    if category:
        clauses.append("category = ?")
        params.append(category.strip())
    if inventory_source:
        clauses.append("inventory_source = ?")
        params.append(inventory_source.strip())

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with db_session() as conn:
        rows = conn.execute(
            f"SELECT * FROM resources {where} ORDER BY province, district, category, name",
            tuple(params),
        ).fetchall()
    return [dict(row) for row in rows]


def get_resource_by_id(resource_id: int) -> dict | None:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM resources WHERE resource_id = ?", (resource_id,)).fetchone()
    return dict(row) if row else None


def create_resource(data: dict, actor_username: str) -> dict:
    now = utc_now_iso()
    with db_session() as conn:
        cursor = conn.execute(
            """
            INSERT INTO resources (
                category, name, province, district, total_quantity, available_quantity,
                unit, availability_status, inventory_source, notes, updated_by, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["category"],
                data["name"],
                data["province"],
                data["district"],
                data["total_quantity"],
                data["available_quantity"],
                data["unit"],
                data["availability_status"],
                data["inventory_source"],
                data.get("notes"),
                actor_username,
                now,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM resources WHERE resource_id = ?", (cursor.lastrowid,)).fetchone()
    return dict(row)


def update_resource(resource_id: int, updates: dict, actor_username: str) -> dict | None:
    now = utc_now_iso()
    allowed = (
        "name",
        "total_quantity",
        "available_quantity",
        "unit",
        "availability_status",
        "inventory_source",
        "notes",
    )
    sets = []
    params = []
    for key in allowed:
        if key in updates and updates[key] is not None:
            sets.append(f"{key} = ?")
            params.append(updates[key])
    if not sets:
        return get_resource_by_id(resource_id)

    sets.append("updated_by = ?")
    params.append(actor_username)
    sets.append("updated_at = ?")
    params.append(now)
    params.append(resource_id)

    with db_session() as conn:
        cur = conn.execute(f"UPDATE resources SET {', '.join(sets)} WHERE resource_id = ?", tuple(params))
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM resources WHERE resource_id = ?", (resource_id,)).fetchone()
    return dict(row)


def list_allocations(
    incident_id: str | None = None,
    approval_status: str | None = None,
) -> list[dict]:
    clauses = []
    params = []
    if incident_id:
        clauses.append("incident_id = ?")
        params.append(incident_id.strip())
    if approval_status:
        clauses.append("approval_status = ?")
        params.append(approval_status.strip())
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with db_session() as conn:
        rows = conn.execute(
            f"SELECT * FROM resource_allocations {where} ORDER BY allocation_id DESC",
            tuple(params),
        ).fetchall()
    return [dict(row) for row in rows]


def save_allocation_recommendations(
    incident_id: str,
    recommendations: list[dict],
    requested_by: str,
) -> list[dict]:
    now = utc_now_iso()
    created = []
    with db_session() as conn:
        # Remove previous *unreviewed* pending recommendations for this incident so re-runs stay tidy.
        conn.execute(
            "DELETE FROM resource_allocations WHERE incident_id = ? AND approval_status = 'Pending Approval'",
            (incident_id,),
        )
        for rec in recommendations:
            cursor = conn.execute(
                """
                INSERT INTO resource_allocations (
                    incident_id, resource_id, category, resource_name, district,
                    requested_quantity, available_at_recommendation, recommended_quantity,
                    shortage_quantity, allocated_quantity, inventory_source,
                    approval_status, milestone_status, rationale, requested_by, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 'Pending Approval', 'Awaiting Approval', ?, ?, ?, ?)
                """,
                (
                    incident_id,
                    rec.get("resource_id"),
                    rec["category"],
                    rec["resource"],
                    rec["location"],
                    int(rec["requested_quantity"]),
                    int(rec["available_quantity"]),
                    int(rec["recommended_quantity"]),
                    int(rec["shortage_quantity"]),
                    rec.get("inventory_source", "Simulated"),
                    rec.get("rationale"),
                    requested_by,
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM resource_allocations WHERE allocation_id = ?",
                (cursor.lastrowid,),
            ).fetchone()
            created.append(dict(row))
    return created


def review_allocation_atomic(
    allocation_id: int,
    decision: str,
    reviewer_username: str,
    review_notes: str | None = None,
    override_quantity: int | None = None,
) -> tuple[dict | None, str | None]:
    """
    Atomically approve or reject a pending resource recommendation.
    Returns (updated_allocation, error_message).
    """
    now = utc_now_iso()
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        alloc = conn.execute(
            "SELECT * FROM resource_allocations WHERE allocation_id = ?",
            (allocation_id,),
        ).fetchone()
        if alloc is None:
            conn.rollback()
            return None, "Allocation recommendation not found."
        if alloc["approval_status"] != "Pending Approval":
            conn.rollback()
            return None, f"Recommendation has already been {alloc['approval_status'].lower()}."

        if decision == "Reject":
            conn.execute(
                """
                UPDATE resource_allocations
                SET approval_status = 'Rejected',
                    milestone_status = 'Cancelled',
                    allocated_quantity = 0,
                    reviewed_by = ?,
                    review_notes = ?,
                    reviewed_at = ?,
                    updated_at = ?
                WHERE allocation_id = ?
                """,
                (reviewer_username, review_notes, now, now, allocation_id),
            )
        else:
            qty_to_allocate = (
                int(override_quantity)
                if override_quantity is not None
                else int(alloc["recommended_quantity"])
            )
            if qty_to_allocate < 0:
                conn.rollback()
                return None, "Allocated quantity cannot be negative."

            resource_id = alloc["resource_id"]
            if resource_id is not None and qty_to_allocate > 0:
                res = conn.execute(
                    "SELECT * FROM resources WHERE resource_id = ?",
                    (resource_id,),
                ).fetchone()
                if res is None:
                    conn.rollback()
                    return None, "Referenced inventory item no longer exists."
                if qty_to_allocate > res["available_quantity"]:
                    conn.rollback()
                    return (
                        None,
                        f"Insufficient stock: requested {qty_to_allocate}, only {res['available_quantity']} available.",
                    )
                new_avail = res["available_quantity"] - qty_to_allocate
                new_avail_status = (
                    "Unavailable" if new_avail == 0
                    else "Limited" if new_avail <= max(1, res["total_quantity"] // 4)
                    else "Available"
                )
                conn.execute(
                    """
                    UPDATE resources
                    SET available_quantity = ?, availability_status = ?, updated_by = ?, updated_at = ?
                    WHERE resource_id = ?
                    """,
                    (new_avail, new_avail_status, reviewer_username, now, resource_id),
                )
            elif resource_id is None and qty_to_allocate > 0:
                conn.rollback()
                return None, "Cannot allocate units for an unstocked item. Add inventory first or approve with 0."

            conn.execute(
                """
                UPDATE resource_allocations
                SET approval_status = 'Approved',
                    milestone_status = 'Allocation Logged (Simulated)',
                    allocated_quantity = ?,
                    reviewed_by = ?,
                    review_notes = ?,
                    reviewed_at = ?,
                    updated_at = ?
                WHERE allocation_id = ?
                """,
                (qty_to_allocate, reviewer_username, review_notes, now, now, allocation_id),
            )

        updated = conn.execute(
            "SELECT * FROM resource_allocations WHERE allocation_id = ?",
            (allocation_id,),
        ).fetchone()
        conn.commit()
        return dict(updated), None
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_allocation_milestone(
    allocation_id: int,
    milestone_status: str,
    notes: str | None = None,
) -> tuple[dict | None, str | None]:
    now = utc_now_iso()
    with db_session() as conn:
        alloc = conn.execute(
            "SELECT * FROM resource_allocations WHERE allocation_id = ?",
            (allocation_id,),
        ).fetchone()
        if alloc is None:
            return None, "Allocation not found."
        if alloc["approval_status"] != "Approved":
            return None, "Milestones can only be updated after human approval."
        conn.execute(
            """
            UPDATE resource_allocations
            SET milestone_status = ?,
                review_notes = COALESCE(?, review_notes),
                updated_at = ?
            WHERE allocation_id = ?
            """,
            (milestone_status, notes, now, allocation_id),
        )
        updated = conn.execute(
            "SELECT * FROM resource_allocations WHERE allocation_id = ?",
            (allocation_id,),
        ).fetchone()
    return dict(updated), None


def save_verification_record(
    incident_id: str,
    verification: dict,
    notes: str | None,
    verified_by: str,
    verified_role: str,
) -> dict:
    details = verification.get("verification_details", {})
    created_at = utc_now_iso()
    with db_session() as conn:
        cursor = conn.execute(
            """
            INSERT INTO verification_records (
                incident_id, team_arrived, medical_support_delivered,
                food_delivered, people_accounted_for, outstanding_requirements,
                verification_status, completed_checks, total_checks,
                is_simulated, notes, verified_by, verified_role, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                incident_id,
                1 if details.get("team_arrived") else 0,
                1 if details.get("medical_support_delivered") else 0,
                1 if details.get("food_delivered") else 0,
                1 if details.get("people_accounted_for") else 0,
                verification.get("outstanding_requirements"),
                verification["verification_status"],
                int(verification["completed_checks"]),
                int(verification["total_checks"]),
                1 if verification.get("is_simulated", True) else 0,
                notes,
                verified_by,
                verified_role,
                created_at,
            ),
        )
        row = conn.execute(
            "SELECT * FROM verification_records WHERE record_id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    result = dict(row)
    for bool_col in ("team_arrived", "medical_support_delivered", "food_delivered", "people_accounted_for", "is_simulated"):
        result[bool_col] = bool(result[bool_col])
    return result


def get_verification_records(incident_id: str) -> list[dict]:
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT * FROM verification_records
            WHERE incident_id = ?
            ORDER BY record_id DESC
            """,
            (incident_id,),
        ).fetchall()
    results = []
    for row in rows:
        item = dict(row)
        for bool_col in ("team_arrived", "medical_support_delivered", "food_delivered", "people_accounted_for", "is_simulated"):
            item[bool_col] = bool(item[bool_col])
        results.append(item)
    return results


def _next_incident_id_on_conn(connection: sqlite3.Connection) -> str:
    rows = connection.execute("SELECT incident_id FROM incidents").fetchall()
    highest_number = 0
    for row in rows:
        inc_id = row["incident_id"]
        if isinstance(inc_id, str) and inc_id.startswith("INC-"):
            parts = inc_id.split("-", 1)
            if len(parts) == 2 and parts[1].isdigit():
                highest_number = max(highest_number, int(parts[1]))
    return f"INC-{highest_number + 1:04d}"


def get_next_incident_id() -> str:
    with db_session() as connection:
        return _next_incident_id_on_conn(connection)


def save_incident(incident: dict) -> None:
    """
    Upsert incident data WITHOUT triggering DELETE + INSERT, so foreign-key
    child rows (tracking tokens, history, notes, public updates) are preserved.
    """
    with db_session() as connection:
        connection.execute(
            """
            INSERT INTO incidents (incident_id, data)
            VALUES (?, ?)
            ON CONFLICT(incident_id) DO UPDATE SET data = excluded.data
            """,
            (incident["incident_id"], json.dumps(incident))
        )


def create_incident_atomic(
    incident_payload: dict,
    tracking_token_hash: str | None = None,
    idempotency_key: str | None = None,
    actor_username: str = "citizen",
    actor_role: str = "public",
    public_message: str | None = None,
) -> tuple[dict, bool]:
    """
    Atomically create a new incident inside a single IMMEDIATE transaction.
    Returns (incident_dict, was_created). If idempotency_key already exists,
    returns (existing_incident_dict, False) without creating a duplicate.
    """
    now = utc_now_iso()
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")

        if idempotency_key:
            existing_key = conn.execute(
                "SELECT incident_id FROM idempotency_keys WHERE idempotency_key = ?",
                (idempotency_key,)
            ).fetchone()
            if existing_key:
                row = conn.execute(
                    "SELECT data FROM incidents WHERE incident_id = ?",
                    (existing_key["incident_id"],)
                ).fetchone()
                conn.commit()
                if row:
                    return json.loads(row["data"]), False

        incident = dict(incident_payload)
        incident["incident_id"] = _next_incident_id_on_conn(conn)
        incident["status"] = incident.get("status") or "Received"
        incident["created_at"] = incident.get("created_at") or now
        incident["updated_at"] = now

        conn.execute(
            "INSERT INTO incidents (incident_id, data) VALUES (?, ?)",
            (incident["incident_id"], json.dumps(incident))
        )

        if tracking_token_hash:
            conn.execute(
                """
                INSERT INTO incident_tracking (incident_id, token_hash, created_at)
                VALUES (?, ?, ?)
                """,
                (incident["incident_id"], tracking_token_hash, now)
            )

        if idempotency_key:
            conn.execute(
                """
                INSERT INTO idempotency_keys (idempotency_key, incident_id, created_at)
                VALUES (?, ?, ?)
                """,
                (idempotency_key, incident["incident_id"], now)
            )

        conn.execute(
            """
            INSERT INTO incident_history
                (incident_id, action, from_status, to_status, actor_username, actor_role, details, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                incident["incident_id"],
                "incident_created",
                None,
                incident["status"],
                actor_username,
                actor_role,
                "Emergency report submitted.",
                now,
            )
        )

        if public_message:
            conn.execute(
                """
                INSERT INTO public_updates
                    (incident_id, message, status_snapshot, created_by, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (incident["incident_id"], public_message, incident["status"], "FloodShield System", now)
            )

        conn.commit()
        return incident, True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def load_incidents() -> list[dict]:
    with db_session() as connection:
        rows = connection.execute(
            "SELECT data FROM incidents ORDER BY rowid"
        ).fetchall()
    return [json.loads(row["data"]) for row in rows]


def get_incident_by_id(incident_id: str) -> dict | None:
    with db_session() as connection:
        row = connection.execute(
            "SELECT data FROM incidents WHERE incident_id = ?",
            (incident_id,)
        ).fetchone()
    return json.loads(row["data"]) if row else None


def get_tracking_token_hash(incident_id: str) -> str | None:
    with db_session() as connection:
        row = connection.execute(
            "SELECT token_hash FROM incident_tracking WHERE incident_id = ?",
            (incident_id,)
        ).fetchone()
    return row["token_hash"] if row else None


def get_public_updates(incident_id: str) -> list[dict]:
    with db_session() as connection:
        rows = connection.execute(
            """
            SELECT message, status_snapshot, created_at
            FROM public_updates
            WHERE incident_id = ?
            ORDER BY id ASC
            """,
            (incident_id,)
        ).fetchall()
    return [dict(row) for row in rows]


def record_incident_history(
    incident_id: str,
    action: str,
    from_status: str | None,
    to_status: str | None,
    actor_username: str,
    actor_role: str,
    details: str | None = None,
) -> None:
    with db_session() as connection:
        connection.execute(
            """
            INSERT INTO incident_history
                (incident_id, action, from_status, to_status, actor_username, actor_role, details, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (incident_id, action, from_status, to_status, actor_username, actor_role, details, utc_now_iso())
        )


def record_audit_log(
    actor_username: str,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    actor_user_id: int | None = None,
    actor_role: str | None = None,
    ip_address: str | None = None,
    details: dict | str | None = None,
) -> None:
    serialized = json.dumps(details) if isinstance(details, dict) else details
    with db_session() as connection:
        connection.execute(
            """
            INSERT INTO audit_logs
                (actor_user_id, actor_username, actor_role, action, resource_type, resource_id, ip_address, details, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                actor_user_id,
                actor_username,
                actor_role,
                action,
                resource_type,
                resource_id,
                ip_address,
                serialized,
                utc_now_iso(),
            )
        )


def add_public_update(incident_id: str, message: str, status_snapshot: str, created_by: str) -> dict:
    created_at = utc_now_iso()
    with db_session() as connection:
        cursor = connection.execute(
            """
            INSERT INTO public_updates
                (incident_id, message, status_snapshot, created_by, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (incident_id, message, status_snapshot, created_by, created_at)
        )
        return {
            "id": cursor.lastrowid,
            "incident_id": incident_id,
            "message": message,
            "status_snapshot": status_snapshot,
            "created_by": created_by,
            "created_at": created_at,
        }


def add_internal_note(
    incident_id: str,
    note: str,
    author_username: str,
    author_role: str,
) -> dict:
    created_at = utc_now_iso()
    with db_session() as connection:
        cursor = connection.execute(
            """
            INSERT INTO internal_notes
                (incident_id, note, author_username, author_role, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (incident_id, note, author_username, author_role, created_at)
        )
        return {
            "id": cursor.lastrowid,
            "incident_id": incident_id,
            "note": note,
            "author_username": author_username,
            "author_role": author_role,
            "created_at": created_at,
        }


def get_internal_notes(incident_id: str) -> list[dict]:
    with db_session() as connection:
        rows = connection.execute(
            """
            SELECT id, incident_id, note, author_username, author_role, created_at
            FROM internal_notes
            WHERE incident_id = ?
            ORDER BY id DESC
            """,
            (incident_id,)
        ).fetchall()
    return [dict(row) for row in rows]


def get_incident_history(incident_id: str) -> list[dict]:
    with db_session() as connection:
        rows = connection.execute(
            """
            SELECT id, incident_id, action, from_status, to_status,
                   actor_username, actor_role, details, created_at
            FROM incident_history
            WHERE incident_id = ?
            ORDER BY id DESC
            """,
            (incident_id,)
        ).fetchall()
    return [dict(row) for row in rows]


def get_audit_logs(limit: int = 100) -> list[dict]:
    safe_limit = max(1, min(limit, 500))
    with db_session() as connection:
        rows = connection.execute(
            """
            SELECT id, actor_user_id, actor_username, actor_role, action,
                   resource_type, resource_id, ip_address, details, created_at
            FROM audit_logs
            ORDER BY id DESC
            LIMIT ?
            """,
            (safe_limit,)
        ).fetchall()
    return [dict(row) for row in rows]
