"""Create LINE tables on PostgreSQL without changing existing participant tables.

Startup runs LINE_TABLE_STATEMENTS only when the database is PostgreSQL.
Every statement is additive. LINE_ROLLBACK_STATEMENTS is never run automatically.
Dropping those four tables removes LINE bindings and delivery history only.
An immediate stop does not need a schema change: set LINE_SEND_ENABLED=false
or LINE_EMERGENCY_STOP=true and restart the service.
"""

LINE_TABLE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS line_bindings (
        user_id UUID PRIMARY KEY,
        line_user_id VARCHAR(64) NOT NULL UNIQUE,
        enabled BOOLEAN NOT NULL DEFAULT TRUE,
        disabled_by_user BOOLEAN NOT NULL DEFAULT FALSE,
        language_code VARCHAR(8) NOT NULL DEFAULT 'zh',
        linked_at TIMESTAMPTZ NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS line_bind_states (
        state VARCHAR(64) PRIMARY KEY,
        user_id UUID NOT NULL,
        language_code VARCHAR(8) NOT NULL DEFAULT 'zh',
        expires_at TIMESTAMPTZ NOT NULL,
        used_at TIMESTAMPTZ
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_line_bind_states_user_id ON line_bind_states (user_id)
    """,
    """
    ALTER TABLE line_bindings ADD COLUMN IF NOT EXISTS disabled_by_user BOOLEAN NOT NULL DEFAULT FALSE
    """,
    """
    CREATE TABLE IF NOT EXISTS line_deliveries (
        id SERIAL PRIMARY KEY,
        user_id UUID NOT NULL,
        reminder_key VARCHAR(80) NOT NULL,
        recommendation_id INTEGER,
        run_id UUID,
        recommended_timing TIMESTAMPTZ NOT NULL,
        recommended_amount INTEGER NOT NULL,
        status VARCHAR(32) NOT NULL,
        detail VARCHAR(200),
        retry_key VARCHAR(36),
        created_at TIMESTAMPTZ NOT NULL,
        sent_at TIMESTAMPTZ,
        CONSTRAINT uq_line_delivery_reminder UNIQUE (user_id, reminder_key)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_line_deliveries_user_id ON line_deliveries (user_id)
    """,
    """
    ALTER TABLE line_deliveries ADD COLUMN IF NOT EXISTS retry_key VARCHAR(36)
    """,
    """
    CREATE TABLE IF NOT EXISTS line_quota_snapshots (
        id SERIAL PRIMARY KEY,
        checked_at TIMESTAMPTZ NOT NULL,
        quota_type VARCHAR(32),
        quota_value INTEGER,
        consumption INTEGER,
        remaining INTEGER,
        note VARCHAR(120)
    )
    """,
)


# Manual rollback only. Do not call this from application startup.
LINE_ROLLBACK_STATEMENTS = (
    "DROP TABLE IF EXISTS line_quota_snapshots",
    "DROP TABLE IF EXISTS line_deliveries",
    "DROP TABLE IF EXISTS line_bind_states",
    "DROP TABLE IF EXISTS line_bindings",
)


def ensure_line_tables(connection):
    for statement in LINE_TABLE_STATEMENTS:
        connection.execute(statement)
