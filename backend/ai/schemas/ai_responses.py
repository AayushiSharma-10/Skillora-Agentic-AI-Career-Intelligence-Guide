from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, StrictBool

ShortText = Annotated[str, Field(min_length=1, max_length=600)]
TextList = Annotated[list[ShortText], Field(max_length=15)]
SummaryText = Annotated[str, Field(max_length=2500)]


class StrictAIModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ResumeAnalysisData(StrictAIModel):
    resume_summary: SummaryText
    professional_summary: SummaryText
    technical_skills: TextList
    soft_skills: TextList
    education: TextList
    work_experience: TextList
    projects: TextList
    certifications: TextList
    strengths: TextList
    areas_for_improvement: TextList
    missing_or_unclear_information: TextList
    improvement_suggestions: TextList
    recommended_skills: TextList
    suitable_job_categories: TextList


class AIUsageMetadata(StrictAIModel):
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)


class ResumeAnalysisResponse(ResumeAnalysisData):
    resume_id: PositiveInt
    ai_generated: bool
    provider: str | None
    model: str | None
    usage: AIUsageMetadata | None


class JobExplanationData(StrictAIModel):
    match_explanation: SummaryText
    important_requirements: TextList
    suitability_suggestions: TextList
    preparation_topics: TextList


class JobExplanationResponse(JobExplanationData):
    resume_id: PositiveInt
    job_id: PositiveInt
    matched_skills: TextList
    missing_skills: TextList
    skill_match: float = Field(ge=0, le=100)
    semantic_match: float = Field(ge=0, le=100)
    final_match: float = Field(ge=0, le=100)
    ai_generated: Literal[True] = True
    provider: str
    model: str
    usage: AIUsageMetadata


class CareerInsightsData(StrictAIModel):
    career_directions: TextList
    suitable_job_categories: TextList
    skill_development_priorities: TextList
    career_improvement_suggestions: TextList


class CareerInsightsResponse(CareerInsightsData):
    resume_id: PositiveInt
    ai_generated: Literal[True] = True
    provider: str
    model: str
    usage: AIUsageMetadata


class AIErrorResponse(StrictAIModel):
    code: str = Field(min_length=1, max_length=80)
    message: str = Field(min_length=1, max_length=240)


class AIHealthResponse(StrictAIModel):
    status: Literal["configured", "not_configured"]


class ResumeAnalysisRequest(StrictAIModel):
    consent_to_external_processing: StrictBool = False


class JobExplanationRequest(StrictAIModel):
    resume_id: PositiveInt
    consent_to_external_processing: StrictBool = False


class CareerInsightsRequest(StrictAIModel):
    consent_to_external_processing: StrictBool = False
