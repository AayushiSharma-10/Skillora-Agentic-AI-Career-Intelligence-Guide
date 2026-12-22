from ai.prompts.resume_prompts import SYSTEM_PROMPT, build_resume_prompt
from ai.providers.base import ProviderResult
from ai.schemas.ai_responses import ResumeAnalysisData
from ai.services.ai_service import AIService, redact_resume_contact_details


class ResumeAIService:
    def __init__(self, ai_service: AIService):
        self.ai_service = ai_service

    async def analyze(
        self,
        *,
        resume_text: str,
        known_skills: list[str],
    ) -> tuple[ResumeAnalysisData, ProviderResult]:
        prompt = build_resume_prompt(
            redact_resume_contact_details(resume_text),
            known_skills,
        )
        return await self.ai_service.generate_structured(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=prompt,
            schema_name="resume_analysis",
            response_model=ResumeAnalysisData,
        )
