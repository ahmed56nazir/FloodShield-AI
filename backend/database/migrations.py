"""
Additive, idempotent SQLite schema migrations for FloodShield AI.

IMPORTANT: Never drops or modifies existing incident records stored in
the legacy `incidents` table.
"""

SCHEMA_VERSION = 4


def run_migrations(connection) -> None:
    connection.execute("PRAGMA foreign_keys = ON")

    # Legacy table preserved as-is so INC-0001..INC-0008 stay intact.
    connection.execute("""
        CREATE TABLE IF NOT EXISTS incidents (
            incident_id TEXT PRIMARY KEY,
            data TEXT NOT NULL
        )
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS schema_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)

    # Administrator & staff accounts (Argon2id password hashes only).
    connection.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            full_name TEXT NOT NULL,
            email TEXT,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK (
                role IN (
                    'super_admin',
                    'disaster_admin',
                    'response_coordinator',
                    'readonly_analyst'
                )
            ),
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            last_login_at TEXT
        )
    """)

    # Server-side opaque sessions (only SHA-256 hash of session token stored).
    connection.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            session_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            revoked_at TEXT,
            ip_address TEXT,
            user_agent TEXT,
            FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE CASCADE
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_sessions_token_hash
        ON sessions (token_hash)
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_sessions_expires_at
        ON sessions (expires_at)
    """)

    # Login rate-limiting ledger.
    connection.execute("""
        CREATE TABLE IF NOT EXISTS login_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            identifier TEXT NOT NULL,
            ip_address TEXT NOT NULL,
            success INTEGER NOT NULL,
            attempted_at TEXT NOT NULL
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_login_attempts_lookup
        ON login_attempts (identifier, ip_address, attempted_at)
    """)

    # Private citizen report tracking tokens (SHA-256 hash only).
    connection.execute("""
        CREATE TABLE IF NOT EXISTS incident_tracking (
            incident_id TEXT PRIMARY KEY,
            token_hash TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (incident_id) REFERENCES incidents (incident_id) ON DELETE CASCADE
        )
    """)

    # Server-side idempotency keys to prevent duplicate report creation.
    connection.execute("""
        CREATE TABLE IF NOT EXISTS idempotency_keys (
            idempotency_key TEXT PRIMARY KEY,
            incident_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (incident_id) REFERENCES incidents (incident_id) ON DELETE CASCADE
        )
    """)

    # Citizen-visible status updates (strictly separated from internal notes).
    connection.execute("""
        CREATE TABLE IF NOT EXISTS public_updates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            incident_id TEXT NOT NULL,
            message TEXT NOT NULL,
            status_snapshot TEXT,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (incident_id) REFERENCES incidents (incident_id) ON DELETE CASCADE
        )
    """)

    # Internal authorized staff notes (never exposed publicly).
    connection.execute("""
        CREATE TABLE IF NOT EXISTS internal_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            incident_id TEXT NOT NULL,
            note TEXT NOT NULL,
            author_username TEXT NOT NULL,
            author_role TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (incident_id) REFERENCES incidents (incident_id) ON DELETE CASCADE
        )
    """)

    # Incident status & workflow history.
    connection.execute("""
        CREATE TABLE IF NOT EXISTS incident_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            incident_id TEXT NOT NULL,
            action TEXT NOT NULL,
            from_status TEXT,
            to_status TEXT,
            actor_username TEXT NOT NULL,
            actor_role TEXT NOT NULL,
            details TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (incident_id) REFERENCES incidents (incident_id) ON DELETE CASCADE
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_incident_history_inc
        ON incident_history (incident_id, created_at)
    """)

    # Security & administrative audit trail.
    connection.execute("""
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            actor_user_id INTEGER,
            actor_username TEXT NOT NULL,
            actor_role TEXT,
            action TEXT NOT NULL,
            resource_type TEXT NOT NULL,
            resource_id TEXT,
            ip_address TEXT,
            details TEXT,
            created_at TEXT NOT NULL
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_audit_logs_created_at
        ON audit_logs (created_at)
    """)

    # Resource inventory (clearly tagged Simulated vs Verified).
    connection.execute("""
        CREATE TABLE IF NOT EXISTS resources (
            resource_id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL CHECK (
                category IN (
                    'Rescue Boats',
                    'Rescue Teams',
                    'Ambulances',
                    'Medical Teams',
                    'Food Supplies',
                    'Drinking Water',
                    'Temporary Shelters',
                    'Emergency Equipment'
                )
            ),
            name TEXT NOT NULL,
            province TEXT NOT NULL,
            district TEXT NOT NULL,
            total_quantity INTEGER NOT NULL CHECK (total_quantity >= 0),
            available_quantity INTEGER NOT NULL CHECK (available_quantity >= 0),
            unit TEXT NOT NULL DEFAULT 'units',
            availability_status TEXT NOT NULL DEFAULT 'Available' CHECK (
                availability_status IN ('Available', 'Limited', 'Unavailable', 'Maintenance')
            ),
            inventory_source TEXT NOT NULL DEFAULT 'Simulated' CHECK (
                inventory_source IN ('Simulated', 'Verified')
            ),
            notes TEXT,
            updated_by TEXT NOT NULL DEFAULT 'system',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_resources_location
        ON resources (province, district, category)
    """)

    # AI resource recommendations & human-approved simulated allocations.
    connection.execute("""
        CREATE TABLE IF NOT EXISTS resource_allocations (
            allocation_id INTEGER PRIMARY KEY AUTOINCREMENT,
            incident_id TEXT NOT NULL,
            resource_id INTEGER,
            category TEXT NOT NULL,
            resource_name TEXT NOT NULL,
            district TEXT NOT NULL,
            requested_quantity INTEGER NOT NULL CHECK (requested_quantity > 0),
            available_at_recommendation INTEGER NOT NULL DEFAULT 0,
            recommended_quantity INTEGER NOT NULL CHECK (recommended_quantity >= 0),
            shortage_quantity INTEGER NOT NULL DEFAULT 0,
            allocated_quantity INTEGER NOT NULL DEFAULT 0,
            inventory_source TEXT NOT NULL DEFAULT 'Simulated',
            approval_status TEXT NOT NULL DEFAULT 'Pending Approval' CHECK (
                approval_status IN ('Pending Approval', 'Approved', 'Rejected')
            ),
            milestone_status TEXT NOT NULL DEFAULT 'Awaiting Approval' CHECK (
                milestone_status IN (
                    'Awaiting Approval',
                    'Allocation Logged (Simulated)',
                    'Preparing (Simulated)',
                    'En Route (Simulated)',
                    'Delivered / On Site (Simulated)',
                    'Cancelled'
                )
            ),
            rationale TEXT,
            requested_by TEXT NOT NULL,
            reviewed_by TEXT,
            review_notes TEXT,
            reviewed_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (incident_id) REFERENCES incidents (incident_id) ON DELETE CASCADE,
            FOREIGN KEY (resource_id) REFERENCES resources (resource_id) ON DELETE SET NULL
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_allocations_incident
        ON resource_allocations (incident_id, approval_status)
    """)

    # Historical log of verification submissions (clearly tagged simulated vs verified).
    connection.execute("""
        CREATE TABLE IF NOT EXISTS verification_records (
            record_id INTEGER PRIMARY KEY AUTOINCREMENT,
            incident_id TEXT NOT NULL,
            team_arrived INTEGER NOT NULL DEFAULT 0,
            medical_support_delivered INTEGER NOT NULL DEFAULT 0,
            food_delivered INTEGER NOT NULL DEFAULT 0,
            people_accounted_for INTEGER NOT NULL DEFAULT 0,
            outstanding_requirements TEXT,
            verification_status TEXT NOT NULL CHECK (
                verification_status IN ('Pending', 'Partially Completed', 'Resolved')
            ),
            completed_checks INTEGER NOT NULL,
            total_checks INTEGER NOT NULL,
            is_simulated INTEGER NOT NULL DEFAULT 1,
            notes TEXT,
            verified_by TEXT NOT NULL,
            verified_role TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (incident_id) REFERENCES incidents (incident_id) ON DELETE CASCADE
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_verification_records_inc
        ON verification_records (incident_id, created_at)
    """)

    connection.execute("""
        INSERT OR REPLACE INTO schema_meta (key, value)
        VALUES ('schema_version', ?)
    """, (str(SCHEMA_VERSION),))
