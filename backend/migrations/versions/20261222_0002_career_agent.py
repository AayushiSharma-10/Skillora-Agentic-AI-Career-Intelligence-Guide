"""Add bounded career-agent conversations and execution metadata."""

from alembic import op
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, func, inspect

revision = "20261222_0002"
down_revision = "20260615_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    tables = set(inspector.get_table_names())

    if "ai_usage_logs" in tables:
        columns = {column["name"] for column in inspector.get_columns("ai_usage_logs")}
        additions = (
            ("execution_status", String(length=24)),
            ("iteration_count", Integer()),
            ("tool_call_count", Integer()),
            ("duration_ms", Integer()),
        )
        for name, column_type in additions:
            if name not in columns:
                op.add_column(
                    "ai_usage_logs",
                    Column(name, column_type, nullable=True),
                )

    if "agent_conversations" not in tables:
        op.create_table(
            "agent_conversations",
            Column("id", Integer(), primary_key=True),
            Column("user_id", Integer(), ForeignKey("users.id"), nullable=False),
            Column("history_json", Text(), nullable=False),
            Column("created_at", DateTime(timezone=True), server_default=func.now()),
            Column("updated_at", DateTime(timezone=True), server_default=func.now()),
            Column("expires_at", DateTime(timezone=True), nullable=False),
        )

    inspector = inspect(bind)
    indexes = {index["name"] for index in inspector.get_indexes("agent_conversations")}
    expected_indexes = (
        ("ix_agent_conversations_user_id", ["user_id"]),
        ("ix_agent_conversations_user_updated", ["user_id", "updated_at"]),
        ("ix_agent_conversations_expires_at", ["expires_at"]),
        ("ix_agent_conversations_id", ["id"]),
    )
    for name, columns in expected_indexes:
        if name not in indexes:
            op.create_index(name, "agent_conversations", columns, unique=False)


def downgrade() -> None:
    pass
