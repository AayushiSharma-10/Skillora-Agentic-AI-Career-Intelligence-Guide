"""Add consent-controlled persistent student career memory."""

from alembic import op
from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
    inspect,
)

revision = "20261223_0006"
down_revision = "20261223_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())

    if "student_memory_settings" not in tables:
        op.create_table(
            "student_memory_settings",
            Column("id", Integer(), primary_key=True),
            Column("user_id", Integer(), ForeignKey("users.id"), nullable=False),
            Column("memory_enabled", Integer(), nullable=False, server_default="1"),
            Column(
                "created_at",
                DateTime(timezone=True),
                server_default=func.now(),
                nullable=False,
            ),
            Column(
                "updated_at",
                DateTime(timezone=True),
                server_default=func.now(),
                nullable=False,
            ),
            UniqueConstraint("user_id", name="uq_student_memory_settings_user"),
        )

    if "student_career_memories" not in tables:
        op.create_table(
            "student_career_memories",
            Column("id", Integer(), primary_key=True),
            Column("user_id", Integer(), ForeignKey("users.id"), nullable=False),
            Column("category", String(length=40), nullable=False),
            Column("content", String(length=500), nullable=False),
            Column("normalized_content", String(length=500), nullable=False),
            Column("source_type", String(length=24), nullable=False),
            Column("confidence", String(length=16), nullable=False, server_default="low"),
            Column(
                "verification_status",
                String(length=24),
                nullable=False,
                server_default="student_confirmed",
            ),
            Column("status", String(length=24), nullable=False, server_default="pending"),
            Column("expires_at", DateTime(timezone=True), nullable=True),
            Column(
                "created_at",
                DateTime(timezone=True),
                server_default=func.now(),
                nullable=False,
            ),
            Column(
                "updated_at",
                DateTime(timezone=True),
                server_default=func.now(),
                nullable=False,
            ),
            UniqueConstraint(
                "user_id",
                "category",
                "normalized_content",
                "status",
                name="uq_student_career_memory",
            ),
        )

    settings_indexes = {
        item["name"]
        for item in inspect(bind).get_indexes("student_memory_settings")
    }
    if "ix_student_memory_settings_user_id" not in settings_indexes:
        op.create_index(
            "ix_student_memory_settings_user_id",
            "student_memory_settings",
            ["user_id"],
            unique=True,
        )

    memory_indexes = {
        item["name"]
        for item in inspect(bind).get_indexes("student_career_memories")
    }
    for name, columns in (
        ("ix_student_career_memories_user_id", ["user_id"]),
        ("ix_student_career_memory_user_status", ["user_id", "status"]),
        (
            "ix_student_career_memory_relevance",
            ["user_id", "category", "updated_at"],
        ),
    ):
        if name not in memory_indexes:
            op.create_index(name, "student_career_memories", columns, unique=False)


def downgrade() -> None:
    pass
