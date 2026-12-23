"""Cache evidence-backed analysis for the current source version of each job."""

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

revision = "20261222_0004"
down_revision = "20261222_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())

    if "job_intelligence_analyses" not in tables:
        op.create_table(
            "job_intelligence_analyses",
            Column("id", Integer(), primary_key=True),
            Column(
                "job_id",
                Integer(),
                ForeignKey("jobs.id", ondelete="CASCADE"),
                nullable=False,
            ),
            Column("source_fingerprint", String(length=64), nullable=False),
            Column("analysis_version", String(length=32), nullable=False),
            Column("provider", String(length=40), nullable=False),
            Column("model", String(length=120), nullable=False),
            Column("analysis_json", Text(), nullable=False),
            Column("input_tokens", Integer(), nullable=True),
            Column("output_tokens", Integer(), nullable=True),
            Column(
                "created_at",
                DateTime(timezone=True),
                server_default=func.now(),
                nullable=False,
            ),
            UniqueConstraint(
                "job_id",
                "source_fingerprint",
                name="uq_job_intelligence_source",
            ),
        )

    indexes = {
        index["name"] for index in inspect(bind).get_indexes("job_intelligence_analyses")
    }
    expected_indexes = (
        ("ix_job_intelligence_analyses_job_id", ["job_id"]),
        ("ix_job_intelligence_job_created", ["job_id", "created_at"]),
    )
    for name, columns in expected_indexes:
        if name not in indexes:
            op.create_index(
                name,
                "job_intelligence_analyses",
                columns,
                unique=False,
            )


def downgrade() -> None:
    pass
