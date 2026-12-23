from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, StrictBool

MemoryCategory = Literal[
    "career_goals",
    "target_job_roles",
    "preferred_industries",
    "existing_skills",
    "learning_preferences",
    "learning_progress",
    "career_interests",
    "project_interests",
    "professional_preferences",
    "career_milestones",
]
MemoryStatus = Literal["pending", "approved", "rejected", "archived"]


class StrictMemoryModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class MemoryCandidateRequest(StrictMemoryModel):
    category: MemoryCategory
    content: Annotated[str, Field(min_length=2, max_length=500)]
    source_type: Literal["student_stated", "ai_candidate"]
    confidence: Literal["high", "medium", "low"] = "low"


class MemoryResponse(StrictMemoryModel):
    memory_id: PositiveInt
    category: MemoryCategory
    content: str
    source_type: Literal["student_stated", "ai_candidate"]
    confidence: Literal["high", "medium", "low"]
    verification_status: Literal[
        "student_confirmed",
        "student_entered",
        "ai_inferred",
    ]
    status: MemoryStatus
    created_at: datetime
    updated_at: datetime
    expires_at: datetime | None = None


class MemoryApproveRequest(StrictMemoryModel):
    pass


class MemoryRejectRequest(StrictMemoryModel):
    pass


class MemoryUpdateRequest(StrictMemoryModel):
    category: MemoryCategory
    content: Annotated[str, Field(min_length=2, max_length=500)]


class MemorySettingsResponse(StrictMemoryModel):
    memory_enabled: bool
    updated_at: datetime


class MemorySettingsUpdateRequest(StrictMemoryModel):
    memory_enabled: StrictBool
