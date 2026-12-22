"""Create the SkillLens-compatible schema and add missing legacy columns."""

from alembic import op
from sqlalchemy import Column, Integer, String, inspect, text

from database import Base
import models

revision = "20261222_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, checkfirst=True)
    inspector = inspect(bind)

    if "users" in inspector.get_table_names():
        columns = {column["name"] for column in inspector.get_columns("users")}
        if "role" not in columns:
            op.add_column(
                "users",
                Column(
                    "role",
                    String(20),
                    nullable=False,
                    server_default="student",
                ),
            )

    if "resumes" in inspector.get_table_names():
        columns = {column["name"] for column in inspector.get_columns("resumes")}
        if "resume_number" not in columns:
            op.add_column(
                "resumes",
                Column("resume_number", Integer(), nullable=True),
            )
            bind.execute(
                text(
                    """
                    UPDATE resumes
                    SET resume_number = ranked.row_number
                    FROM (
                        SELECT id,
                               ROW_NUMBER() OVER (
                                   PARTITION BY user_id ORDER BY id
                               ) AS row_number
                        FROM resumes
                    ) AS ranked
                    WHERE resumes.id = ranked.id
                    """
                )
            )
            op.alter_column(
                "resumes",
                "resume_number",
                existing_type=Integer(),
                nullable=False,
            )

        constraints = {
            constraint["name"]
            for constraint in inspect(bind).get_unique_constraints("resumes")
        }
        if "uq_user_resume_number" not in constraints:
            op.create_unique_constraint(
                "uq_user_resume_number",
                "resumes",
                ["user_id", "resume_number"],
            )

    if "jobs" in inspector.get_table_names():
        columns = {column["name"] for column in inspector.get_columns("jobs")}
        additions = {
            "source_id": String(100),
            "company": String(255),
            "location": String(255),
            "work_type": String(100),
            "salary_range": String(100),
        }
        for name, column_type in additions.items():
            if name not in columns:
                op.add_column(
                    "jobs",
                    Column(name, column_type, nullable=True),
                )

        indexes = {index["name"] for index in inspect(bind).get_indexes("jobs")}
        if "ix_jobs_source_id" not in indexes:
            op.create_index(
                "ix_jobs_source_id",
                "jobs",
                ["source_id"],
                unique=True,
                postgresql_where=text("source_id IS NOT NULL"),
                sqlite_where=text("source_id IS NOT NULL"),
            )


def downgrade() -> None:
    pass
