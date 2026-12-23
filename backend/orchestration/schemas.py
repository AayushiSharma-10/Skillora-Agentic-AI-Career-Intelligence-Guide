from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, StrictBool

SpecialistName = Literal[
    "resume_intelligence",
    "job_intelligence",
    "skill_gap_learning",
    "career_intelligence",
]


class StrictOrchestrationModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class OrchestrationRequest(StrictOrchestrationModel):
    message: Annotated[str, Field(min_length=1, max_length=8000)]
    consent_to_external_processing: StrictBool
    conversation_id: PositiveInt | None = None
    resume_id: PositiveInt | None = None
    job_id: PositiveInt | None = None


class OrchestrationMemoryCandidate(StrictOrchestrationModel):
    category: str
    content: Annotated[str, Field(min_length=2, max_length=500)]
    source_type: Literal["student_stated", "ai_candidate"] = "student_stated"


class SpecialistResult(StrictOrchestrationModel):
    specialist: SpecialistName
    status: Literal["completed", "failed", "skipped"]
    summary: Annotated[str, Field(max_length=1600)]
    data: dict = Field(default_factory=dict)


class SynthesisData(StrictOrchestrationModel):
    response: Annotated[str, Field(min_length=1, max_length=4000)]
    sections: Annotated[list[str], Field(max_length=12)]
    partial_warnings: Annotated[list[str], Field(max_length=12)]


class OrchestrationResponse(StrictOrchestrationModel):
    request_id: str
    conversation_id: PositiveInt | None = None
    intent: Literal[
        "resume_review",
        "job_comparison",
        "skill_gap",
        "learning_progress",
        "career_readiness",
        "career_guidance",
        "general",
    ]
    selected_specialists: list[SpecialistName]
    specialist_results: list[SpecialistResult]
    memory_candidates: list[OrchestrationMemoryCandidate]
    message: str
    partial_result: bool
