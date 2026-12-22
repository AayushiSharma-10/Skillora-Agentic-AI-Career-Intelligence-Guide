import re
from dataclasses import dataclass
from uuid import uuid4

from ai.errors import AIInvalidResponseError
from ai.providers.base import ProviderResult
from ai.services.ai_service import AIService, redact_resume_contact_details
from resume_intelligence.prompts import (
    SYSTEM_PROMPT,
    build_resume_intelligence_prompt,
)
from resume_intelligence.quality import evaluate_resume_quality
from resume_intelligence.schemas import (
    CareerSuitability,
    ResumeImprovementSuggestion,
    ResumeIntelligenceData,
    ResumeIntelligenceDraft,
)

ANALYSIS_VERSION = "1"
NUMBER_PATTERN = re.compile(r"\b\d+(?:[.,]\d+)?\s*%?\b")


@dataclass(frozen=True)
class SavedJobMatch:
    job_id: int
    job_title: str
    final_match: float
    matched_skills: list[str]
    missing_skills: list[str]


class ResumeIntelligenceService:
    def __init__(self, ai_service: AIService):
        self.ai_service = ai_service

    async def analyze(
        self,
        *,
        resume_text: str,
        known_skills: list[str],
        saved_matches: list[SavedJobMatch],
    ) -> tuple[ResumeIntelligenceData, ProviderResult]:
        original_text = resume_text.strip()
        if not original_text:
            raise ValueError("Resume text is required for analysis")

        redacted_text = redact_resume_contact_details(original_text)
        match_payload = [
            {
                "job_id": match.job_id,
                "job_title": match.job_title,
                "final_match": match.final_match,
                "matched_skills": match.matched_skills,
                "missing_skills": match.missing_skills,
            }
            for match in saved_matches
        ]
        draft, provider_result = await self.ai_service.generate_structured(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=build_resume_intelligence_prompt(
                redacted_text,
                known_skills,
                match_payload,
            ),
            schema_name="resume_intelligence",
            response_model=ResumeIntelligenceDraft,
        )
        self._validate_evidence(draft, redacted_text)

        matches_by_id = {match.job_id: match for match in saved_matches}
        if len(matches_by_id) != len(saved_matches):
            raise AIInvalidResponseError()
        career_suitability = []
        assessed_job_ids = set()
        for assessment in draft.career_suitability:
            saved_match = matches_by_id.get(assessment.job_id)
            if saved_match is None or assessment.job_id in assessed_job_ids:
                raise AIInvalidResponseError()
            assessed_job_ids.add(assessment.job_id)
            career_suitability.append(
                CareerSuitability(
                    job_id=saved_match.job_id,
                    job_title=saved_match.job_title,
                    deterministic_match_score=saved_match.final_match,
                    rationale=assessment.rationale,
                )
            )

        improvements = []
        for suggestion in draft.improvements:
            if suggestion.suggested_rewrite:
                self._validate_rewrite_numbers(
                    suggestion.suggested_rewrite,
                    redacted_text,
                )
            improvements.append(
                ResumeImprovementSuggestion(
                    suggestion_id=str(uuid4()),
                    category=suggestion.category,
                    observed_gap=suggestion.observed_gap,
                    recommendation=suggestion.recommendation,
                    suggested_rewrite=suggestion.suggested_rewrite,
                )
            )

        limitations = [
            "Visual formatting cannot be evaluated from extracted PDF text.",
        ]
        if not saved_matches:
            limitations.append(
                "Career suitability against available jobs is not assessed because no saved job matches exist."
            )
        return (
            ResumeIntelligenceData(
                profile=draft.profile,
                known_skills=known_skills,
                quality=evaluate_resume_quality(original_text, known_skills),
                strengths=draft.strengths,
                weaknesses=draft.weaknesses,
                improvements=improvements,
                career_suitability=career_suitability,
                limitations=limitations,
            ),
            provider_result,
        )

    @staticmethod
    def _validate_evidence(draft: ResumeIntelligenceDraft, resume_text: str) -> None:
        normalized_resume = _normalize_evidence(resume_text)
        payload = draft.model_dump(mode="python")
        for item in _walk_dicts(payload):
            evidence = item.get("evidence")
            if evidence is None:
                continue
            if not isinstance(evidence, list) or not evidence:
                raise AIInvalidResponseError()
            for quote in evidence:
                normalized_quote = _normalize_evidence(quote)
                if not normalized_quote or normalized_quote not in normalized_resume:
                    raise AIInvalidResponseError()

    @staticmethod
    def _validate_rewrite_numbers(rewrite: str, resume_text: str) -> None:
        source_numbers = {
            number.casefold() for number in NUMBER_PATTERN.findall(resume_text)
        }
        suggested_numbers = {
            number.casefold() for number in NUMBER_PATTERN.findall(rewrite)
        }
        if not suggested_numbers.issubset(source_numbers):
            raise AIInvalidResponseError()


def _normalize_evidence(value: str) -> str:
    return " ".join(value.casefold().split())


def _walk_dicts(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk_dicts(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_dicts(child)
