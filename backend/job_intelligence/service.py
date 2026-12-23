from ai.errors import AIInvalidResponseError
from ai.providers.base import ProviderResult
from ai.services.ai_service import AIService
from job_intelligence.prompts import (
    JOB_ANALYSIS_SYSTEM_PROMPT,
    JOB_SUITABILITY_SYSTEM_PROMPT,
    job_analysis_prompt,
    job_suitability_prompt,
)
from job_intelligence.schemas import (
    JobAnalysisDraft,
    JobSuitabilityDraft,
    JobSuitabilityGeneration,
)

ANALYSIS_VERSION = "1"


def _normalized(text: str) -> str:
    return " ".join(text.split()).casefold()


def _quote_is_present(quote: str, source: str) -> bool:
    return " ".join(quote.split()) in " ".join(source.split())


def _validate_quotes(claims, source: str) -> None:
    if any(
        not _quote_is_present(quote, source)
        for claim in claims
        for quote in claim.evidence
    ):
        raise AIInvalidResponseError()


def validate_job_analysis(data: JobAnalysisDraft, description: str) -> None:
    if any(
        not _quote_is_present(quote, description)
        for quote in data.summary_evidence
    ):
        raise AIInvalidResponseError()
    claims = [
        *data.requirements,
        *data.responsibilities,
        *data.experience_requirements,
        *data.education_requirements,
        *data.certifications,
    ]
    _validate_quotes(claims, description)


def validate_suitability(
    data: JobSuitabilityDraft,
    analysis: JobAnalysisDraft,
    description: str,
    resume_text: str,
) -> None:
    if any(
        not _quote_is_present(quote, description)
        for quote in data.summary_evidence.job_evidence
    ) or any(
        not _quote_is_present(quote, resume_text)
        for quote in data.summary_evidence.resume_evidence
    ):
        raise AIInvalidResponseError()
    requirement_lookup = {_normalized(item.claim) for item in analysis.requirements}
    for finding in data.findings:
        if _normalized(finding.requirement) not in requirement_lookup:
            raise AIInvalidResponseError()
        if finding.fit == "not_evidenced" and finding.resume_evidence:
            raise AIInvalidResponseError()
        if finding.fit != "not_evidenced" and not finding.resume_evidence:
            raise AIInvalidResponseError()
        if any(not _quote_is_present(quote, description) for quote in finding.job_evidence):
            raise AIInvalidResponseError()
        if any(
            not _quote_is_present(quote, resume_text)
            for quote in finding.resume_evidence
        ):
            raise AIInvalidResponseError()


class JobIntelligenceService:
    def __init__(self, ai_service: AIService):
        self.ai_service = ai_service

    async def analyze(
        self, *, description: str
    ) -> tuple[JobAnalysisDraft, ProviderResult]:
        data, result = await self.ai_service.generate_structured(
            system_prompt=JOB_ANALYSIS_SYSTEM_PROMPT,
            user_prompt=job_analysis_prompt(description),
            schema_name="skillora_job_analysis",
            response_model=JobAnalysisDraft,
        )
        validate_job_analysis(data, description)
        return data, result

    async def assess(
        self,
        *,
        description: str,
        resume_text: str,
        analysis: JobAnalysisDraft | None,
    ) -> tuple[JobAnalysisDraft, JobSuitabilityDraft, ProviderResult]:
        if analysis is None:
            response_model = JobSuitabilityGeneration
            schema_name = "skillora_job_suitability_with_analysis"
        else:
            response_model = JobSuitabilityDraft
            schema_name = "skillora_job_suitability"

        generated, result = await self.ai_service.generate_structured(
            system_prompt=JOB_SUITABILITY_SYSTEM_PROMPT,
            user_prompt=job_suitability_prompt(
                description=description,
                resume_text=resume_text,
                analysis=analysis.model_dump(mode="json") if analysis else None,
            ),
            schema_name=schema_name,
            response_model=response_model,
        )
        if isinstance(generated, JobSuitabilityGeneration):
            job_analysis = generated.job_analysis
            suitability = generated.suitability
        else:
            if analysis is None:
                raise AIInvalidResponseError()
            job_analysis = analysis
            suitability = generated

        validate_job_analysis(job_analysis, description)
        validate_suitability(suitability, job_analysis, description, resume_text)
        return job_analysis, suitability, result
