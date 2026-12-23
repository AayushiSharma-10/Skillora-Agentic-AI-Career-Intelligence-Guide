from sqlalchemy import (
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    email = Column(String(255), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False, default="student")


class Resume(Base):
    __tablename__ = "resumes"
    __table_args__ = (
        UniqueConstraint("user_id", "resume_number", name="uq_user_resume_number"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    resume_number = Column(Integer, nullable=False)
    filename = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False)
    extracted_text = Column(Text, nullable=True)
    skills = Column(Text, nullable=True)
    uploaded_at = Column(DateTime(timezone=True), server_default=func.now())


class Job(Base):
    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, index=True)
    source_id = Column(String(100), unique=True, nullable=True, index=True)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=False)
    required_skills = Column(Text, nullable=True)
    company = Column(String(255), nullable=True)
    location = Column(String(255), nullable=True)
    work_type = Column(String(100), nullable=True)
    salary_range = Column(String(100), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class MatchResult(Base):
    __tablename__ = "match_results"
    __table_args__ = (
        UniqueConstraint("user_id", "resume_id", "job_id", name="uq_user_resume_job_match"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    resume_id = Column(Integer, ForeignKey("resumes.id"), nullable=False, index=True)
    job_id = Column(Integer, ForeignKey("jobs.id"), nullable=False, index=True)
    skill_match = Column(Float, nullable=False)
    semantic_match = Column(Float, nullable=False)
    final_match = Column(Float, nullable=False)
    matched_skills = Column(Text, nullable=True)
    missing_skills = Column(Text, nullable=True)
    recommendations = Column(Text, nullable=True)
    roadmap = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    job = relationship("Job")
    resume = relationship("Resume")


class AIUsageLog(Base):
    __tablename__ = "ai_usage_logs"
    __table_args__ = (
        Index("ix_ai_usage_user_created_at", "user_id", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    feature = Column(String(40), nullable=False)
    provider = Column(String(40), nullable=False)
    model = Column(String(120), nullable=False)
    status = Column(String(16), nullable=False)
    error_code = Column(String(80), nullable=True)
    input_tokens = Column(Integer, nullable=True)
    output_tokens = Column(Integer, nullable=True)
    execution_status = Column(String(24), nullable=True)
    iteration_count = Column(Integer, nullable=True)
    tool_call_count = Column(Integer, nullable=True)
    duration_ms = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)


class AgentConversation(Base):
    __tablename__ = "agent_conversations"
    __table_args__ = (
        Index("ix_agent_conversations_user_updated", "user_id", "updated_at"),
        Index("ix_agent_conversations_expires_at", "expires_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    history_json = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now())
    expires_at = Column(DateTime(timezone=True), nullable=False)


class ResumeIntelligenceReport(Base):
    __tablename__ = "resume_intelligence_reports"
    __table_args__ = (
        Index(
            "ix_resume_intelligence_user_resume_created",
            "user_id",
            "resume_id",
            "created_at",
        ),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    resume_id = Column(Integer, ForeignKey("resumes.id"), nullable=False, index=True)
    analysis_version = Column(String(32), nullable=False)
    provider = Column(String(40), nullable=False)
    model = Column(String(120), nullable=False)
    report_json = Column(Text, nullable=False)
    input_tokens = Column(Integer, nullable=True)
    output_tokens = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ResumeSuggestionDecision(Base):
    __tablename__ = "resume_suggestion_decisions"
    __table_args__ = (
        UniqueConstraint(
            "report_id",
            "suggestion_id",
            name="uq_resume_suggestion_decision",
        ),
    )

    id = Column(Integer, primary_key=True)
    report_id = Column(
        Integer,
        ForeignKey("resume_intelligence_reports.id"),
        nullable=False,
        index=True,
    )
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    suggestion_id = Column(String(36), nullable=False)
    decision = Column(String(16), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class JobIntelligenceAnalysis(Base):
    __tablename__ = "job_intelligence_analyses"
    __table_args__ = (
        UniqueConstraint(
            "job_id",
            "source_fingerprint",
            name="uq_job_intelligence_source",
        ),
        Index("ix_job_intelligence_job_created", "job_id", "created_at"),
    )

    id = Column(Integer, primary_key=True)
    job_id = Column(
        Integer,
        ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_fingerprint = Column(String(64), nullable=False)
    analysis_version = Column(String(32), nullable=False)
    provider = Column(String(40), nullable=False)
    model = Column(String(120), nullable=False)
    analysis_json = Column(Text, nullable=False)
    input_tokens = Column(Integer, nullable=True)
    output_tokens = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class StudentSkillEvidence(Base):
    __tablename__ = "student_skill_evidence"
    __table_args__ = (
        Index(
            "ix_student_skill_evidence_user_normalized",
            "user_id",
            "normalized_name",
        ),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    resume_id = Column(
        Integer,
        ForeignKey("resumes.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    skill_name = Column(String(120), nullable=False)
    normalized_name = Column(String(120), nullable=False)
    category = Column(String(60), nullable=False)
    proficiency = Column(String(24), nullable=False, default="Unknown")
    evidence_source = Column(String(40), nullable=False)
    evidence_description = Column(Text, nullable=False)
    confidence = Column(String(16), nullable=False)
    verification_status = Column(String(24), nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class LearningGapReport(Base):
    __tablename__ = "learning_gap_reports"
    __table_args__ = (
        Index("ix_learning_gap_reports_user_created", "user_id", "created_at"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    resume_id = Column(
        Integer,
        ForeignKey("resumes.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    target_job_ids_json = Column(Text, nullable=False)
    career_goal = Column(String(300), nullable=True)
    report_json = Column(Text, nullable=False)
    provider = Column(String(40), nullable=True)
    model = Column(String(120), nullable=True)
    input_tokens = Column(Integer, nullable=True)
    output_tokens = Column(Integer, nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class LearningRoadmap(Base):
    __tablename__ = "learning_roadmaps"
    __table_args__ = (
        Index("ix_learning_roadmaps_user_created", "user_id", "created_at"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    gap_report_id = Column(
        Integer,
        ForeignKey("learning_gap_reports.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    resume_id = Column(
        Integer,
        ForeignKey("resumes.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    career_goal = Column(String(300), nullable=True)
    target_job_ids_json = Column(Text, nullable=False)
    roadmap_json = Column(Text, nullable=False)
    provider = Column(String(40), nullable=True)
    model = Column(String(120), nullable=True)
    input_tokens = Column(Integer, nullable=True)
    output_tokens = Column(Integer, nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class LearningActivity(Base):
    __tablename__ = "learning_activities"
    __table_args__ = (
        Index("ix_learning_activity_user_status", "user_id", "status"),
        Index("ix_learning_activity_roadmap_sequence", "roadmap_id", "sequence"),
    )

    id = Column(Integer, primary_key=True)
    roadmap_id = Column(
        Integer,
        ForeignKey("learning_roadmaps.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    stage = Column(String(40), nullable=False)
    skill_name = Column(String(120), nullable=False)
    learning_objective = Column(Text, nullable=False)
    prerequisites_json = Column(Text, nullable=False)
    sequence = Column(Integer, nullable=False)
    practical_exercises_json = Column(Text, nullable=False)
    mini_project = Column(Text, nullable=False)
    portfolio_project = Column(Text, nullable=False)
    estimated_duration = Column(String(100), nullable=True)
    completion_criteria = Column(Text, nullable=False)
    evidence_required = Column(Text, nullable=False)
    status = Column(String(24), nullable=False, default="not_started")
    personal_notes = Column(Text, nullable=True)
    project_evidence = Column(Text, nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class StudentMemorySetting(Base):
    __tablename__ = "student_memory_settings"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, unique=True, index=True)
    memory_enabled = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class StudentCareerMemory(Base):
    __tablename__ = "student_career_memories"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "category",
            "normalized_content",
            "status",
            name="uq_student_career_memory",
        ),
        Index(
            "ix_student_career_memory_user_status",
            "user_id",
            "status",
        ),
        Index(
            "ix_student_career_memory_relevance",
            "user_id",
            "category",
            "updated_at",
        ),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    category = Column(String(40), nullable=False)
    content = Column(String(500), nullable=False)
    normalized_content = Column(String(500), nullable=False)
    source_type = Column(String(24), nullable=False)
    confidence = Column(String(16), nullable=False, default="low")
    verification_status = Column(String(24), nullable=False, default="student_confirmed")
    status = Column(String(24), nullable=False, default="pending")
    expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class CareerGoal(Base):
    __tablename__ = "career_goals"
    __table_args__ = (
        Index("ix_career_goals_user_status", "user_id", "status"),
        Index("ix_career_goals_user_updated", "user_id", "updated_at"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(300), nullable=False)
    description = Column(Text, nullable=True)
    target_role = Column(String(200), nullable=True)
    target_skill = Column(String(120), nullable=True)
    target_date = Column(DateTime(timezone=True), nullable=True)
    roadmap_id = Column(
        Integer,
        ForeignKey("learning_roadmaps.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    status = Column(String(24), nullable=False, default="not_started")
    completion_evidence = Column(Text, nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
