from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, StrictBool

ShortText = Annotated[str, Field(min_length=1, max_length=600)]
EvidenceList = Annotated[list[ShortText], Field(min_length=1, max_length=3)]


class StrictJobModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class JobEvidenceClaim(StrictJobModel):
    claim: ShortText
    classification: Literal["explicit", "inferred"]
    evidence: EvidenceList


class JobRequirement(JobEvidenceClaim):
    category: Literal[
        "technical_skill",
        "soft_skill",
        "experience",
        "education",
        "certification",
        "language",
        "availability",
        "other",
    ]
    importance: Literal["must_have", "preferred", "unspecified"]


class JobSuitabilitySummaryEvidence(StrictJobModel):
    job_evidence: EvidenceList
    resume_evidence: Annotated[list[ShortText], Field(max_length=3)]


class JobAnalysisDraft(StrictJobModel):
    summary: Annotated[str, Field(min_length=1, max_length=1600)]
    summary_evidence: EvidenceList
    requirements: Annotated[list[JobRequirement], Field(max_length=30)]
    responsibilities: Annotated[list[JobEvidenceClaim], Field(max_length=20)]
    experience_requirements: Annotated[list[JobEvidenceClaim], Field(max_length=15)]
    education_requirements: Annotated[list[JobEvidenceClaim], Field(max_length=15)]
    certifications: Annotated[list[JobEvidenceClaim], Field(max_length=15)]
    limitations: Annotated[list[ShortText], Field(max_length=10)]


class JobSuitabilityFinding(StrictJobModel):
    requirement: ShortText
    fit: Literal["matched", "partial", "not_evidenced"]
    reasoning: Annotated[str, Field(min_length=1, max_length=800)]
    job_evidence: EvidenceList
    resume_evidence: Annotated[list[ShortText], Field(max_length=3)]


class JobSuitabilityDraft(StrictJobModel):
    summary: Annotated[str, Field(min_length=1, max_length=1600)]
    summary_evidence: JobSuitabilitySummaryEvidence
    overall_assessment: Literal[
        "strong", "moderate", "developing", "insufficient_evidence"
    ]
    findings: Annotated[list[JobSuitabilityFinding], Field(max_length=30)]
    limitations: Annotated[list[ShortText], Field(max_length=10)]


class JobSuitabilityGeneration(StrictJobModel):
    job_analysis: JobAnalysisDraft
    suitability: JobSuitabilityDraft


class JobAnalysisRequest(StrictJobModel):
    consent_to_external_processing: StrictBool = False


class JobSuitabilityRequest(StrictJobModel):
    resume_id: PositiveInt
    consent_to_external_processing: StrictBool = False


class JobRecordFields(StrictJobModel):
    job_id: PositiveInt
    title: str
    company: str | None
    location: str | None
    work_type: str | None
    salary_range: str | None
    skill_tags: list[str]


class AIUsageMetadata(StrictJobModel):
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)


class JobAnalysisResponse(JobAnalysisDraft):
    job: JobRecordFields
    analysis_version: str
    created_at: str
    ai_generated: Literal[True] = True
    provider: str
    model: str
    usage: AIUsageMetadata


class DeterministicMatchSnapshot(StrictJobModel):
    match_id: PositiveInt
    skill_match: float = Field(ge=0, le=100)
    semantic_match: float = Field(ge=0, le=100)
    final_match: float = Field(ge=0, le=100)
    matched_skills: list[str]
    missing_skills: list[str]


class JobSuitabilityResponse(JobSuitabilityDraft):
    job: JobRecordFields
    resume_id: PositiveInt
    deterministic_match: DeterministicMatchSnapshot | None
    ai_generated: Literal[True] = True
    provider: str
    model: str
    usage: AIUsageMetadata


class JobComparisonRequest(StrictJobModel):
    job_ids: Annotated[list[PositiveInt], Field(min_length=2, max_length=5)]
    resume_id: PositiveInt | None = None


class JobComparisonItem(StrictJobModel):
    job: JobRecordFields
    saved_match: DeterministicMatchSnapshot | None
    analysis: JobAnalysisDraft | None


class JobComparisonResponse(StrictJobModel):
    resume_id: PositiveInt | None
    jobs: list[JobComparisonItem]


class JobRecommendationItem(StrictJobModel):
    job: JobRecordFields
    saved_match: DeterministicMatchSnapshot


class JobRecommendationResponse(StrictJobModel):
    resume_id: PositiveInt
    recommendations: list[JobRecommendationItem]
    filters_applied: dict[str, str | None]
