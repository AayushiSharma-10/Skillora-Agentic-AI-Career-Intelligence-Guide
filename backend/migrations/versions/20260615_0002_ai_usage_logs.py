"""Add privacy-preserving AI usage metadata."""

from alembic import op
from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, func, inspect

revision = "20260615_0002"
down_revision = "20261222_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "ai_usage_logs" not in inspect(bind).get_table_names():
        op.create_table(
            "ai_usage_logs",
            Column("id", Integer(), primary_key=True),
            Column("user_id", Integer(), ForeignKey("users.id"), nullable=False),
            Column("feature", String(length=40), nullable=False),
            Column("provider", String(length=40), nullable=False),
            Column("model", String(length=120), nullable=False),
            Column("status", String(length=16), nullable=False),
            Column("error_code", String(length=80), nullable=True),
            Column("input_tokens", Integer(), nullable=True),
            Column("output_tokens", Integer(), nullable=True),
            Column("created_at", DateTime(timezone=True), server_default=func.now()),
        )
        op.create_index(
            "ix_ai_usage_user_created_at",
            "ai_usage_logs",
            ["user_id", "created_at"],
        )
        op.create_index("ix_ai_usage_logs_user_id", "ai_usage_logs", ["user_id"])
        op.create_index(
            "ix_ai_usage_logs_created_at",
            "ai_usage_logs",
            ["created_at"],
        )
        op.create_index(
            "ix_ai_usage_logs_id",
            "ai_usage_logs",
            ["id"],
            unique=False,
        )


def downgrade() -> None:
    pass
