"""Add student-owned career goals for Phase Eight."""

from alembic import op
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, func, inspect

revision = "20261223_0007"
down_revision = "20261223_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    if "career_goals" not in tables:
        op.create_table(
            "career_goals",
            Column("id", Integer(), primary_key=True),
            Column("user_id", Integer(), ForeignKey("users.id"), nullable=False),
            Column("title", String(length=300), nullable=False),
            Column("description", Text(), nullable=True),
            Column("target_role", String(length=200), nullable=True),
            Column("target_skill", String(length=120), nullable=True),
            Column("target_date", DateTime(timezone=True), nullable=True),
            Column(
                "roadmap_id",
                Integer(),
                ForeignKey("learning_roadmaps.id", ondelete="SET NULL"),
                nullable=True,
            ),
            Column("status", String(length=24), nullable=False, server_default="not_started"),
            Column("completion_evidence", Text(), nullable=True),
            Column("completed_at", DateTime(timezone=True), nullable=True),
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
        )

    indexes = {item["name"] for item in inspect(bind).get_indexes("career_goals")}
    for name, columns in (
        ("ix_career_goals_user_id", ["user_id"]),
        ("ix_career_goals_roadmap_id", ["roadmap_id"]),
        ("ix_career_goals_user_status", ["user_id", "status"]),
        ("ix_career_goals_user_updated", ["user_id", "updated_at"]),
    ):
        if name not in indexes:
            op.create_index(name, "career_goals", columns, unique=False)


def downgrade() -> None:
    pass
