from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from ai.schemas.ai_responses import AIUsageMetadata

PositiveId = Annotated[int, Field(gt=0, strict=True)]
ToolLimit = Annotated[int, Field(ge=1, le=10, strict=True)]


class StrictToolArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ResumeIdArguments(StrictToolArguments):
    resume_id: PositiveId


class ResumeJobArguments(StrictToolArguments):
    resume_id: PositiveId
    job_id: PositiveId


class SearchJobsArguments(StrictToolArguments):
    query: Annotated[str, Field(min_length=1, max_length=120)]
    location: Annotated[str | None, Field(max_length=100)]
    limit: ToolLimit


class JobMatchesArguments(StrictToolArguments):
    resume_id: PositiveId
    limit: ToolLimit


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
