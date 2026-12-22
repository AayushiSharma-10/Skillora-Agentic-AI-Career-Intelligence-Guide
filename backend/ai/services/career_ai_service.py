from ai.prompts.career_prompts import SYSTEM_PROMPT, build_career_prompt
from ai.providers.base import ProviderResult
from ai.schemas.ai_responses import CareerInsightsData
from ai.services.ai_service import AIService, redact_resume_contact_details


class CareerAIService:
    def __init__(self, ai_service: AIService):
        self.ai_service = ai_service

    async def generate_insights(
        self,
        *,
        resume_text: str,
        extracted_skills: list[str],
        saved_matches: list[dict],
    ) -> tuple[CareerInsightsData, ProviderResult]:
        prompt = build_career_prompt(
            resume_text=redact_resume_contact_details(resume_text),
            extracted_skills=extracted_skills,
            saved_matches=saved_matches,
        )
        return await self.ai_service.generate_structured(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=prompt,
            schema_name="career_insights",
            response_model=CareerInsightsData,
        )
