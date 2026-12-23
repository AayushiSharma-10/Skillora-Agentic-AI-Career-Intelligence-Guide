from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, StrictBool

ShortText = Annotated[str, Field(min_length=1, max_length=300)]
MediumText = Annotated[str, Field(min_length=1, max_length=1200)]
TextList = Annotated[list[ShortText], Field(max_length=15)]


class StrictLearningModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class StudentSkillEvidenceItem(StrictLearningModel):
    skill_name: ShortText
    normalized_name: ShortText
    category: ShortText
    proficiency: Literal["Beginner", "Intermediate", "Advanced", "Expert", "Unknown"]
    evidence_source: Literal[
        "resume_extracted",
        "resume_inferred",
        "saved_match",
        "job_intelligence",
        "student_entered",
        "career_goal",
    ]
    evidence_description: MediumText
    confidence: Literal["high", "medium", "low"]
    verification_status: Literal["verified", "inferred", "student_entered", "needs_verification"]


class SkillProfileResponse(StrictLearningModel):
    resume_id: PositiveInt | None
    skills: list[StudentSkillEvidenceItem]


class StudentEvidenceRequest(StrictLearningModel):
    skill_name: ShortText
    proficiency: Literal["Beginner", "Intermediate", "Advanced", "Expert", "Unknown"] = "Unknown"
    evidence_description: MediumText
    category: ShortText | None = None
    resume_id: PositiveInt | None = None
    confidence: Literal["high", "medium", "low"] = "medium"


class GapTarget(StrictLearningModel):
    job_id: PositiveInt | None = None
    job_title: ShortText
    requirement_type: Literal["required", "preferred", "career_goal"]
    importance: Literal["high", "medium", "low"]


class SkillGapItem(StrictLearningModel):
    skill_name: ShortText
    normalized_name: ShortText
    category: ShortText
    target_requirements: list[GapTarget]
    current_evidence: list[StudentSkillEvidenceItem]
    classification: Literal[
        "already_demonstrated",
        "partially_demonstrated",
        "missing",
        "needs_verification",
        "preferred_but_not_mandatory",
    ]
    importance: Literal["high", "medium", "low"]
    priority: Literal["high", "medium", "low"]
    explanation: MediumText
    recommended_learning_objective: ShortText
    priority_explanation: MediumText


class SkillGapReportData(StrictLearningModel):
    resume_id: PositiveInt | None
    career_goal: ShortText | None
    target_job_ids: list[PositiveInt]
    general_role_analysis: bool
    deterministic_match_snapshots: dict[str, dict]
    already_demonstrated: list[SkillGapItem]
    partially_demonstrated: list[SkillGapItem]
    missing_required: list[SkillGapItem]
    missing_preferred: list[SkillGapItem]
    needs_verification: list[SkillGapItem]
    priorities: list[SkillGapItem]
    limitations: TextList


class SkillGapAnalyzeRequest(StrictLearningModel):
    resume_id: PositiveInt | None = None
    job_ids: Annotated[list[PositiveInt], Field(max_length=5)] = []
    career_goal: Annotated[str | None, Field(max_length=300)] = None
    consent_to_external_processing: StrictBool = False


class SkillGapReportResponse(SkillGapReportData):
    report_id: PositiveInt
    created_at: datetime
    ai_generated: bool
    provider: str | None
    model: str | None
    usage: dict


class LearningActivityDraft(StrictLearningModel):
    stage: Literal[
        "Foundation",
        "Core skills",
        "Practical application",
        "Portfolio development",
        "Job-readiness preparation",
    ]
    skill_name: ShortText
    learning_objective: MediumText
    prerequisites: TextList
    practical_exercises: TextList
    mini_project: MediumText
    portfolio_project: MediumText
    estimated_duration: Annotated[str | None, Field(max_length=100)]
    completion_criteria: MediumText
    evidence_required: MediumText


class LearningRoadmapDraft(StrictLearningModel):
    learning_goal: MediumText
    summary: MediumText
    limitations: TextList
    stages: Annotated[list[LearningActivityDraft], Field(min_length=1, max_length=30)]


class LearningRoadmapCreateRequest(StrictLearningModel):
    gap_report_id: PositiveInt | None = None
    resume_id: PositiveInt | None = None
    job_ids: Annotated[list[PositiveInt], Field(max_length=5)] = []
    career_goal: Annotated[str | None, Field(max_length=300)] = None
    consent_to_external_processing: StrictBool = False


class LearningActivityResponse(StrictLearningModel):
    activity_id: PositiveInt
    roadmap_id: PositiveInt
    stage: str
    skill_name: ShortText
    learning_objective: MediumText
    prerequisites: list[str]
    sequence: int = Field(ge=1)
    practical_exercises: list[str]
    mini_project: MediumText
    portfolio_project: MediumText
    estimated_duration: str | None
    completion_criteria: MediumText
    evidence_required: MediumText
    status: Literal["not_started", "in_progress", "completed"]
    personal_notes: str | None
    project_evidence: str | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class LearningRoadmapResponse(StrictLearningModel):
    roadmap_id: PositiveInt
    gap_report_id: PositiveInt | None
    resume_id: PositiveInt | None
    career_goal: str | None
    target_job_ids: list[PositiveInt]
    learning_goal: MediumText
    summary: MediumText
    limitations: list[str]
    activities: list[LearningActivityResponse]
    created_at: datetime
    ai_generated: bool
    provider: str | None
    model: str | None
    usage: dict


class LearningActivityUpdateRequest(StrictLearningModel):
    status: Literal["not_started", "in_progress", "completed"]
    personal_notes: Annotated[str | None, Field(max_length=3000)] = None
    project_evidence: Annotated[str | None, Field(max_length=3000)] = None
    proficiency: Literal["Beginner", "Intermediate", "Advanced", "Expert", "Unknown"] | None = None
    completion_confirmed: StrictBool = False


class LearningProgressResponse(StrictLearningModel):
    roadmap_id: PositiveInt
    learning_goal: ShortText
    total_activities: int
    completed_activities: int
    in_progress_activities: int
    not_started_activities: int
    completion_percentage: float = Field(ge=0, le=100)
    activities: list[LearningActivityResponse]


class LearningInsightsResponse(StrictLearningModel):
    completed_activities: int
    in_progress_activities: int
    remaining_gap_count: int
    demonstrated_skills: list[ShortText]
    shared_target_skills: list[ShortText]
    recently_completed_activity_names: list[ShortText]
    recommended_next_actions: list[ShortText]
    caveat: MediumText
