from ai.prompts.job_prompts import SYSTEM_PROMPT, build_job_prompt
from ai.providers.base import ProviderResult
from ai.schemas.ai_responses import JobExplanationData
from ai.services.ai_service import AIService, redact_resume_contact_details


class JobAIService:
    def __init__(self, ai_service: AIService):
        self.ai_service = ai_service

    async def explain(
        self,
        *,
        resume_text: str,
        job_description: str,
        matched_skills: list[str],
        missing_skills: list[str],
        scores: dict[str, float],
    ) -> tuple[JobExplanationData, ProviderResult]:
        prompt = build_job_prompt(
            resume_text=redact_resume_contact_details(resume_text),
            job_description=job_description,
            matched_skills=matched_skills,
            missing_skills=missing_skills,
            scores=scores,
        )
        return await self.ai_service.generate_structured(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=prompt,
            schema_name="job_explanation",
            response_model=JobExplanationData,
        )
