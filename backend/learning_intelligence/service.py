from ai.providers.base import ProviderResult
from ai.services.ai_service import AIService
from learning_intelligence.prompt import ROADMAP_SYSTEM_PROMPT, roadmap_prompt
from learning_intelligence.schemas import LearningRoadmapDraft


class LearningRoadmapService:
    def __init__(self, ai_service: AIService):
        self.ai_service = ai_service

    async def generate(
        self,
        *,
        report: dict,
        profile: list[dict],
    ) -> tuple[LearningRoadmapDraft, ProviderResult]:
        data, result = await self.ai_service.generate_structured(
            system_prompt=ROADMAP_SYSTEM_PROMPT,
            user_prompt=roadmap_prompt(report=report, profile=profile),
            schema_name="skillora_learning_roadmap",
            response_model=LearningRoadmapDraft,
        )
        return data, result
