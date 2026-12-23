from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, StrictBool

ShortText = Annotated[str, Field(min_length=1, max_length=300)]
MediumText = Annotated[str, Field(min_length=1, max_length=1500)]
ReadinessStatus = Literal["Strong", "Developing", "Needs attention", "Insufficient data"]
GoalStatus = Literal["not_started", "in_progress", "completed", "paused", "archived"]


class StrictCareerModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CareerDataPoint(StrictCareerModel):
    label: ShortText
    value: MediumText
    source: ShortText
    classification: Literal["verified", "extracted", "inferred", "student_entered", "historical"]
    timestamp: datetime | None = None


class ReadinessDimension(StrictCareerModel):
    name: Literal[
        "Resume readiness",
        "Skill readiness",
        "Job alignment",
        "Learning progress",
        "Portfolio readiness",
        "Career goal alignment",
    ]
    status: ReadinessStatus
    supporting_evidence: list[CareerDataPoint]
    missing_information: list[ShortText]
    recommended_improvements: list[ShortText]
    sources: list[ShortText]
    last_updated: datetime | None = None
    explanation: MediumText




class CareerReadinessResponse(StrictCareerModel):
    dimensions: list[ReadinessDimension]
    limitation: MediumText


class CareerGoalResponse(StrictCareerModel):
    goal_id: PositiveInt
    title: ShortText
    description: str | None
    target_role: str | None
    target_skill: str | None
    target_date: datetime | None
    roadmap_id: PositiveInt | None
    status: GoalStatus
    completion_evidence: str | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class CareerOverviewResponse(StrictCareerModel):
    current_goals: list[CareerGoalResponse]
    target_roles: list[ShortText]
    resume_status: ShortText
    demonstrated_skills: list[ShortText]
    missing_required_skills: list[ShortText]
    saved_job_count: int = Field(ge=0)
    saved_match_count: int = Field(ge=0)
    learning_completed: int = Field(ge=0)
    learning_remaining: int = Field(ge=0)
    project_evidence_count: int = Field(ge=0)


class CareerProgressResponse(StrictCareerModel):
    resume_improvements_approved: int = Field(ge=0)
    learning_completed: int = Field(ge=0)
    learning_in_progress: int = Field(ge=0)
    learning_remaining: int = Field(ge=0)
    skills_with_evidence: list[ShortText]
    project_evidence_count: int = Field(ge=0)
    goals_completed: int = Field(ge=0)
    goals_active: int = Field(ge=0)
    trend_note: MediumText


class CareerTimelineEvent(StrictCareerModel):
    event_id: ShortText
    event_type: ShortText
    title: ShortText
    description: MediumText
    occurred_at: datetime | None
    source: ShortText
    actor: Literal["student", "system"]


class CareerRecommendation(StrictCareerModel):
    recommendation_id: ShortText
    title: ShortText
    explanation: MediumText
    supporting_evidence: list[CareerDataPoint]
    dimension: ShortText
    priority: Literal["high", "medium", "low"]
    suggested_next_step: MediumText
    source_record: ShortText | None = None


class CareerGoalCreateRequest(StrictCareerModel):
    title: ShortText
    description: Annotated[str | None, Field(max_length=1500)] = None
    target_role: Annotated[str | None, Field(max_length=200)] = None
    target_skill: Annotated[str | None, Field(max_length=120)] = None
    target_date: datetime | None = None
    roadmap_id: PositiveInt | None = None


class CareerGoalUpdateRequest(StrictCareerModel):
    title: ShortText | None = None
    description: Annotated[str | None, Field(max_length=1500)] = None
    target_role: Annotated[str | None, Field(max_length=200)] = None
    target_skill: Annotated[str | None, Field(max_length=120)] = None
    target_date: datetime | None = None
    roadmap_id: PositiveInt | None = None
    status: GoalStatus | None = None


class CareerGoalCompleteRequest(StrictCareerModel):
    completion_evidence: Annotated[str, Field(min_length=2, max_length=1500)]
    completion_confirmed: StrictBool
