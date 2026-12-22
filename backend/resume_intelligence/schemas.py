from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveInt

from ai.schemas.ai_responses import AIUsageMetadata

ShortText = Annotated[str, Field(min_length=1, max_length=600)]
EvidenceText = Annotated[str, Field(min_length=1, max_length=300)]
EvidenceList = Annotated[list[EvidenceText], Field(min_length=1, max_length=3)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class GroundedField(StrictModel):
    value: ShortText
    classification: Literal["extracted", "inferred"]
    evidence: EvidenceList
    confidence: Literal["high", "medium", "low"]


class ResumeExperience(StrictModel):
    role_summary: GroundedField
    responsibilities: list[GroundedField] = Field(max_length=3)
    achievements: list[GroundedField] = Field(max_length=3)


class ResumeProject(StrictModel):
    name: GroundedField
    description: GroundedField
    technologies: list[GroundedField] = Field(max_length=5)
    demonstrated_skills: list[GroundedField] = Field(max_length=5)


class ResumeProfile(StrictModel):
    professional_summary: GroundedField | None
    career_objective: GroundedField | None
    education: list[GroundedField] = Field(max_length=4)
    technical_skills: list[GroundedField] = Field(max_length=8)
    soft_skills: list[GroundedField] = Field(max_length=5)
    work_experience: list[ResumeExperience] = Field(max_length=3)
    projects: list[ResumeProject] = Field(max_length=3)
    certifications: list[GroundedField] = Field(max_length=5)
    achievements: list[GroundedField] = Field(max_length=5)
    career_progression: list[GroundedField] = Field(max_length=4)


class ResumeImprovementDraft(StrictModel):
    category: Literal[
        "clarity",
        "specificity",
        "skills",
        "experience",
        "projects",
        "education",
        "structure",
    ]
    observed_gap: GroundedField
    recommendation: ShortText
    suggested_rewrite: Annotated[str, Field(max_length=800)]


class CareerFitDraft(StrictModel):
    job_id: PositiveInt
    rationale: GroundedField


class ResumeIntelligenceDraft(StrictModel):
    profile: ResumeProfile
    strengths: list[GroundedField] = Field(max_length=4)
    weaknesses: list[GroundedField] = Field(max_length=4)
    improvements: list[ResumeImprovementDraft] = Field(max_length=4)
    career_suitability: list[CareerFitDraft] = Field(max_length=3)


class QualityCategory(StrictModel):
    name: str
    weight: int = Field(ge=0, le=100)
    score: int | None = Field(default=None, ge=0, le=100)
    evaluated: bool
    explanation: str


class ResumeQualityAssessment(StrictModel):
    overall_score: int | None = Field(default=None, ge=0, le=100)
    evaluated_weight: int = Field(ge=0, le=100)
    categories: list[QualityCategory]
    not_assessed: list[str]


class ResumeImprovementSuggestion(StrictModel):
    suggestion_id: str = Field(min_length=36, max_length=36)
    category: str
    observed_gap: GroundedField
    recommendation: str
    suggested_rewrite: str
    decision: Literal["accepted", "rejected"] | None = None


class CareerSuitability(StrictModel):
    job_id: PositiveInt
    job_title: str
    deterministic_match_score: float = Field(ge=0, le=100)
    rationale: GroundedField


class ResumeIntelligenceData(StrictModel):
    profile: ResumeProfile
    known_skills: list[str]
    quality: ResumeQualityAssessment
    strengths: list[GroundedField]
    weaknesses: list[GroundedField]
    improvements: list[ResumeImprovementSuggestion]
    career_suitability: list[CareerSuitability]
    limitations: list[str]


class ResumeIntelligenceResponse(ResumeIntelligenceData):
    report_id: PositiveInt
    resume_id: PositiveInt
    analysis_version: str
    created_at: datetime
    ai_generated: Literal[True] = True
    provider: str
    model: str
    usage: AIUsageMetadata


class ResumeSuggestionDecisionRequest(StrictModel):
    decision: Literal["accepted", "rejected"]


class ResumeHistoryItem(StrictModel):
    report_id: PositiveInt
    resume_id: PositiveInt
    analysis_version: str
    created_at: datetime
    overall_score: int | None = Field(default=None, ge=0, le=100)
