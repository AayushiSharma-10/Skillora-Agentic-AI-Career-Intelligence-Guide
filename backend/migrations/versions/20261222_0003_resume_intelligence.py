"""Add private resume-intelligence report history and suggestion decisions."""

from alembic import op
from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    inspect,
)

revision = "20261222_0003"
down_revision = "20261222_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())

    if "resume_intelligence_reports" not in tables:
        op.create_table(
            "resume_intelligence_reports",
            Column("id", Integer(), primary_key=True),
            Column("user_id", Integer(), ForeignKey("users.id"), nullable=False),
            Column("resume_id", Integer(), ForeignKey("resumes.id"), nullable=False),
            Column("analysis_version", String(length=32), nullable=False),
            Column("provider", String(length=40), nullable=False),
            Column("model", String(length=120), nullable=False),
            Column("report_json", Text(), nullable=False),
            Column("input_tokens", Integer(), nullable=True),
            Column("output_tokens", Integer(), nullable=True),
            Column(
                "created_at",
                DateTime(timezone=True),
                server_default=func.now(),
                nullable=False,
            ),
        )

    report_indexes = {
        index["name"] for index in inspect(bind).get_indexes("resume_intelligence_reports")
    }
    report_expected_indexes = (
        ("ix_resume_intelligence_reports_user_id", ["user_id"]),
        ("ix_resume_intelligence_reports_resume_id", ["resume_id"]),
        (
            "ix_resume_intelligence_user_resume_created",
            ["user_id", "resume_id", "created_at"],
        ),
    )
    for name, columns in report_expected_indexes:
        if name not in report_indexes:
            op.create_index(name, "resume_intelligence_reports", columns, unique=False)

    if "resume_suggestion_decisions" not in set(inspect(bind).get_table_names()):
        op.create_table(
            "resume_suggestion_decisions",
            Column("id", Integer(), primary_key=True),
            Column(
                "report_id",
                Integer(),
                ForeignKey("resume_intelligence_reports.id"),
                nullable=False,
            ),
            Column("user_id", Integer(), ForeignKey("users.id"), nullable=False),
            Column("suggestion_id", String(length=36), nullable=False),
            Column("decision", String(length=16), nullable=False),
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
                "report_id",
                "suggestion_id",
                name="uq_resume_suggestion_decision",
            ),
        )

    decision_indexes = {
        index["name"] for index in inspect(bind).get_indexes("resume_suggestion_decisions")
    }
    for name, column in (
        ("ix_resume_suggestion_decisions_report_id", "report_id"),
        ("ix_resume_suggestion_decisions_user_id", "user_id"),
    ):
        if name not in decision_indexes:
            op.create_index(
                name,
                "resume_suggestion_decisions",
                [column],
                unique=False,
            )


def downgrade() -> None:
    pass
