"""Add student skill evidence and persistent learning gap/roadmap progress."""

from alembic import op
from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
    inspect,
)

revision = "20261223_0005"
down_revision = "20261222_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())

    if "student_skill_evidence" not in tables:
        op.create_table(
            "student_skill_evidence",
            Column("id", Integer(), primary_key=True),
            Column("user_id", Integer(), ForeignKey("users.id"), nullable=False),
            Column(
                "resume_id",
                Integer(),
                ForeignKey("resumes.id", ondelete="SET NULL"),
                nullable=True,
            ),
            Column("skill_name", String(120), nullable=False),
            Column("normalized_name", String(120), nullable=False),
            Column("category", String(60), nullable=False),
            Column("proficiency", String(24), nullable=False, server_default="Unknown"),
            Column("evidence_source", String(40), nullable=False),
            Column("evidence_description", Text(), nullable=False),
            Column("confidence", String(16), nullable=False),
            Column("verification_status", String(24), nullable=False),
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

    if "learning_gap_reports" not in tables:
        op.create_table(
            "learning_gap_reports",
            Column("id", Integer(), primary_key=True),
            Column("user_id", Integer(), ForeignKey("users.id"), nullable=False),
            Column(
                "resume_id",
                Integer(),
                ForeignKey("resumes.id", ondelete="SET NULL"),
                nullable=True,
            ),
            Column("target_job_ids_json", Text(), nullable=False),
            Column("career_goal", String(300), nullable=True),
            Column("report_json", Text(), nullable=False),
            Column("provider", String(40), nullable=True),
            Column("model", String(120), nullable=True),
            Column("input_tokens", Integer(), nullable=True),
            Column("output_tokens", Integer(), nullable=True),
            Column(
                "created_at",
                DateTime(timezone=True),
                server_default=func.now(),
                nullable=False,
            ),
        )

    if "learning_roadmaps" not in tables:
        op.create_table(
            "learning_roadmaps",
            Column("id", Integer(), primary_key=True),
            Column("user_id", Integer(), ForeignKey("users.id"), nullable=False),
            Column(
                "gap_report_id",
                Integer(),
                ForeignKey("learning_gap_reports.id", ondelete="SET NULL"),
                nullable=True,
            ),
            Column(
                "resume_id",
                Integer(),
                ForeignKey("resumes.id", ondelete="SET NULL"),
                nullable=True,
            ),
            Column("career_goal", String(300), nullable=True),
            Column("target_job_ids_json", Text(), nullable=False),
            Column("roadmap_json", Text(), nullable=False),
            Column("provider", String(40), nullable=True),
            Column("model", String(120), nullable=True),
            Column("input_tokens", Integer(), nullable=True),
            Column("output_tokens", Integer(), nullable=True),
            Column(
                "created_at",
                DateTime(timezone=True),
                server_default=func.now(),
                nullable=False,
            ),
        )

    if "learning_activities" not in tables:
        op.create_table(
            "learning_activities",
            Column("id", Integer(), primary_key=True),
            Column(
                "roadmap_id",
                Integer(),
                ForeignKey("learning_roadmaps.id", ondelete="CASCADE"),
                nullable=False,
            ),
            Column("user_id", Integer(), ForeignKey("users.id"), nullable=False),
            Column("stage", String(40), nullable=False),
            Column("skill_name", String(120), nullable=False),
            Column("learning_objective", Text(), nullable=False),
            Column("prerequisites_json", Text(), nullable=False),
            Column("sequence", Integer(), nullable=False),
            Column("practical_exercises_json", Text(), nullable=False),
            Column("mini_project", Text(), nullable=False),
            Column("portfolio_project", Text(), nullable=False),
            Column("estimated_duration", String(100), nullable=True),
            Column("completion_criteria", Text(), nullable=False),
            Column("evidence_required", Text(), nullable=False),
            Column("status", String(24), nullable=False, server_default="not_started"),
            Column("personal_notes", Text(), nullable=True),
            Column("project_evidence", Text(), nullable=True),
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

    if "student_skill_evidence" in inspect(bind).get_table_names():
        indexes = {item["name"] for item in inspect(bind).get_indexes("student_skill_evidence")}
        if "ix_student_skill_evidence_user_id" not in indexes:
            op.create_index("ix_student_skill_evidence_user_id", "student_skill_evidence", ["user_id"])
        if "ix_student_skill_evidence_resume_id" not in indexes:
            op.create_index("ix_student_skill_evidence_resume_id", "student_skill_evidence", ["resume_id"])
        if "ix_student_skill_evidence_user_normalized" not in indexes:
            op.create_index(
                "ix_student_skill_evidence_user_normalized",
                "student_skill_evidence",
                ["user_id", "normalized_name"],
            )

    for table, index_name, columns in (
        ("learning_gap_reports", "ix_learning_gap_reports_user_id", ["user_id"]),
        ("learning_gap_reports", "ix_learning_gap_reports_resume_id", ["resume_id"]),
        ("learning_gap_reports", "ix_learning_gap_reports_user_created", ["user_id", "created_at"]),
        ("learning_roadmaps", "ix_learning_roadmaps_user_id", ["user_id"]),
        ("learning_roadmaps", "ix_learning_roadmaps_gap_report_id", ["gap_report_id"]),
        ("learning_roadmaps", "ix_learning_roadmaps_resume_id", ["resume_id"]),
        ("learning_roadmaps", "ix_learning_roadmaps_user_created", ["user_id", "created_at"]),
        ("learning_activities", "ix_learning_activities_user_id", ["user_id"]),
        ("learning_activities", "ix_learning_activities_roadmap_id", ["roadmap_id"]),
        ("learning_activities", "ix_learning_activity_user_status", ["user_id", "status"]),
        ("learning_activities", "ix_learning_activity_roadmap_sequence", ["roadmap_id", "sequence"]),
    ):
        names = {item["name"] for item in inspect(bind).get_indexes(table)}
        if index_name not in names:
            op.create_index(index_name, table, columns, unique=False)


def downgrade() -> None:
    pass
