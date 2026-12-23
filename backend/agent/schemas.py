from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from ai.schemas.ai_responses import AIUsageMetadata

PositiveId = Annotated[int, Field(gt=0, strict=True)]
ToolLimit = Annotated[int, Field(ge=1, le=10, strict=True)]


class StrictToolArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class EmptyToolArguments(StrictToolArguments):
    scope: Literal["all"]


class ResumeIdArguments(StrictToolArguments):
    resume_id: PositiveId


class ResumeJobArguments(StrictToolArguments):
    resume_id: PositiveId
    job_id: PositiveId


class JobIdArguments(StrictToolArguments):
    job_id: PositiveId


class CompareJobsArguments(StrictToolArguments):
    job_ids: Annotated[list[PositiveId], Field(min_length=2, max_length=5)]
    resume_id: PositiveId | None


class JobIntelligenceArguments(StrictToolArguments):
    job_id: PositiveId
    resume_id: PositiveId | None


class SearchJobsArguments(StrictToolArguments):
    query: Annotated[str, Field(min_length=1, max_length=120)]
    location: Annotated[str | None, Field(max_length=100)]
    limit: ToolLimit


class JobMatchesArguments(StrictToolArguments):
    resume_id: PositiveId
    limit: ToolLimit


class SkillProfileArguments(StrictToolArguments):
    resume_id: PositiveId | None


class SkillGapArguments(StrictToolArguments):
    resume_id: PositiveId | None


class LearningRoadmapToolArguments(StrictToolArguments):
    gap_report_id: PositiveId | None


class LearningProgressArguments(StrictToolArguments):
    roadmap_id: PositiveId


class UpdateLearningProgressArguments(StrictToolArguments):
    activity_id: PositiveId
    status: Literal["not_started", "in_progress", "completed"]
    personal_notes: Annotated[str | None, Field(max_length=3000)]
    project_evidence: Annotated[str | None, Field(max_length=3000)]
    completion_confirmed: StrictBool


class SkillRecommendationsArguments(StrictToolArguments):
    resume_id: PositiveId | None


class CareerGoalToolCreateArguments(StrictToolArguments):
    title: Annotated[str, Field(min_length=1, max_length=300)]
    description: Annotated[str | None, Field(max_length=1500)]
    target_role: Annotated[str | None, Field(max_length=200)]
    target_skill: Annotated[str | None, Field(max_length=120)]
    roadmap_id: PositiveId | None


class CareerGoalToolIdArguments(StrictToolArguments):
    goal_id: PositiveId


class CareerGoalToolUpdateArguments(StrictToolArguments):
    goal_id: PositiveId
    title: Annotated[str | None, Field(max_length=300)]
    description: Annotated[str | None, Field(max_length=1500)]
    target_role: Annotated[str | None, Field(max_length=200)]
    target_skill: Annotated[str | None, Field(max_length=120)]
    status: Literal["not_started", "in_progress", "paused", "archived"] | None


class AgentChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: Annotated[str, Field(min_length=1, max_length=8000)]
    consent_to_external_processing: StrictBool
    conversation_id: PositiveId | None = None
    resume_id: PositiveId | None = None
    job_id: PositiveId | None = None


class AgentToolActivity(BaseModel):
    tool_name: str
    status: Literal["completed", "failed", "rejected", "skipped"]
    summary: str


class AgentChatResponse(BaseModel):
    conversation_id: int
    message: str
    status: Literal["completed", "limit_reached"]
    iterations: int
    tool_call_count: int
    tool_activities: list[AgentToolActivity]
    usage: AIUsageMetadata


class AgentHealthResponse(BaseModel):
    status: Literal["ready", "disabled", "not_configured"]
    enabled: bool
    provider_configured: bool
    tool_count: int
