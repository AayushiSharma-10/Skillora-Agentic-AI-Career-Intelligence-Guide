import json
import logging
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session, joinedload

from ai.config import AISettings
from ai.errors import AIServiceError
from ai.providers.base import ProviderResult
from ai.schemas.ai_responses import (
    AIErrorResponse,
    AIHealthResponse,
    AIUsageMetadata,
    CareerInsightsRequest,
    CareerInsightsResponse,
    JobExplanationRequest,
    JobExplanationResponse,
    ResumeAnalysisRequest,
    ResumeAnalysisResponse,
)
from ai.services.ai_service import AIService
from ai.services.career_ai_service import CareerAIService
from ai.services.job_ai_service import JobAIService
from ai.services.resume_ai_service import ResumeAIService
from ai.usage import finish_usage_log as _finish_usage_log
from ai.usage import start_usage_log as _start_usage_log
from auth import get_db, require_student
from models import Job, MatchResult, Resume, User

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/ai", tags=["AI career intelligence"])

AI_ERROR_RESPONSES = {
    400: {"model": AIErrorResponse},
    404: {"model": AIErrorResponse},
    500: {"model": AIErrorResponse},
    413: {"model": AIErrorResponse},
    422: {"model": AIErrorResponse},
    429: {"model": AIErrorResponse},
    502: {"model": AIErrorResponse},
    503: {"model": AIErrorResponse},
    504: {"model": AIErrorResponse},
}

AI_OPERATION = Callable[
    [],
    Awaitable[tuple[BaseModel, ProviderResult]],
]


def error_response(
    status_code: int,
    code: str,
    message: str,
    *,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=AIErrorResponse(code=code, message=message).model_dump(),
        headers=headers,
    )


def get_ai_settings(request: Request) -> AISettings | None:
    return getattr(request.app.state, "ai_settings", None)


def get_ai_service(request: Request) -> AIService | None:
    return getattr(request.app.state, "ai_service", None)


async def _execute_feature(
    *,
    request: Request,
    db: Session,
    student: User,
    feature: str,
    operation: AI_OPERATION,
) -> tuple[BaseModel, ProviderResult] | JSONResponse:
    settings = get_ai_settings(request)
    service = get_ai_service(request)
    if settings is None or service is None or not settings.is_configured:
        return error_response(
            503,
            "ai_not_configured",
            "AI features are not configured.",
        )

    usage = _start_usage_log(db, student, settings, feature)
    if usage is None:
        return error_response(
            429,
            "ai_usage_limit",
            "The AI request limit has been reached. Try again later.",
        )

    try:
        generated, provider_result = await operation()
    except AIServiceError as exc:
        _finish_usage_log(db, usage.id, error_code=exc.code)
        logger.warning("AI feature %s failed with %s", feature, exc.code)
        headers = (
            {"Retry-After": str(exc.retry_after)}
            if exc.retry_after is not None
            else None
        )
        return error_response(
            exc.status_code,
            exc.code,
            exc.public_message,
            headers=headers,
        )

    _finish_usage_log(db, usage.id, result=provider_result)
    return generated, provider_result


def _usage_metadata(result: ProviderResult) -> AIUsageMetadata:
    return AIUsageMetadata(
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
    )


def _student_resume(db: Session, student: User, resume_id: int) -> Resume | None:
    return (
        db.query(Resume)
        .filter(Resume.id == resume_id, Resume.user_id == student.id)
        .first()
    )


def _resume_input(resume: Resume) -> tuple[str, list[str]] | None:
    extracted_text = (resume.extracted_text or "").strip()
    if not extracted_text:
        return None

    skills = json.loads(resume.skills or "[]")
    if not isinstance(skills, list) or not all(isinstance(skill, str) for skill in skills):
        raise ValueError("Stored resume skills are not a list of strings")
    return extracted_text, skills


def _json_string_list(value: str | None) -> list[str]:
    parsed = json.loads(value or "[]")
    if not isinstance(parsed, list) or not all(isinstance(item, str) for item in parsed):
        raise ValueError("Stored match skills are not a list of strings")
    return parsed


@router.get("/health", response_model=AIHealthResponse)
def ai_health(request: Request) -> AIHealthResponse:
    settings = get_ai_settings(request)
    return AIHealthResponse(
        status="configured" if settings and settings.is_configured else "not_configured"
    )


@router.post(
    "/resumes/{resume_id}/analysis",
    response_model=ResumeAnalysisResponse,
    responses=AI_ERROR_RESPONSES,
)
async def analyze_resume(
    resume_id: int,
    payload: ResumeAnalysisRequest,
    request: Request,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    if not payload.consent_to_external_processing:
        return error_response(
            400,
            "consent_required",
            "Explicit consent is required before sending resume data to the configured AI provider.",
        )

    resume = _student_resume(db, student, resume_id)
    if resume is None:
        return error_response(404, "resume_not_found", "Resume not found.")
    resume_input = _resume_input(resume)
    if resume_input is None:
        return error_response(
            422,
            "resume_text_unavailable",
            "This resume has no extractable text to analyze.",
        )
    resume_text, skills = resume_input
    ai_service = get_ai_service(request)
    if ai_service is None:
        return error_response(503, "ai_not_configured", "AI features are not configured.")

    execution = await _execute_feature(
        request=request,
        db=db,
        student=student,
        feature="resume_analysis",
        operation=lambda: ResumeAIService(ai_service).analyze(
            resume_text=resume_text,
            known_skills=skills,
        ),
    )
    if isinstance(execution, JSONResponse):
        return execution

    data, provider_result = execution
    return ResumeAnalysisResponse(
        **data.model_dump(),
        resume_id=resume.id,
        ai_generated=True,
        provider=provider_result.provider,
        model=provider_result.model,
        usage=_usage_metadata(provider_result),
    )


@router.post(
    "/jobs/{job_id}/explanation",
    response_model=JobExplanationResponse,
    responses=AI_ERROR_RESPONSES,
)
async def explain_job_match(
    job_id: int,
    payload: JobExplanationRequest,
    request: Request,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    if not payload.consent_to_external_processing:
        return error_response(
            400,
            "consent_required",
            "Explicit consent is required before sending resume data to the configured AI provider.",
        )

    resume = _student_resume(db, student, payload.resume_id)
    if resume is None:
        return error_response(404, "resume_not_found", "Resume not found.")
    resume_input = _resume_input(resume)
    if resume_input is None:
        return error_response(
            422,
            "resume_text_unavailable",
            "This resume has no extractable text to analyze.",
        )

    saved_match = (
        db.query(MatchResult)
        .filter(
            MatchResult.user_id == student.id,
            MatchResult.resume_id == resume.id,
            MatchResult.job_id == job_id,
        )
        .first()
    )
    if saved_match is None:
        return error_response(
            404,
            "saved_match_not_found",
            "Run the existing match workflow before requesting an AI explanation.",
        )
    job = db.query(Job).filter(Job.id == job_id).first()
    if job is None:
        return error_response(404, "job_not_found", "Job not found.")

    resume_text, _ = resume_input
    matched_skills = _json_string_list(saved_match.matched_skills)
    missing_skills = _json_string_list(saved_match.missing_skills)
    scores = {
        "skill_match": saved_match.skill_match,
        "semantic_match": saved_match.semantic_match,
        "final_match": saved_match.final_match,
    }
    ai_service = get_ai_service(request)
    if ai_service is None:
        return error_response(503, "ai_not_configured", "AI features are not configured.")
    execution = await _execute_feature(
        request=request,
        db=db,
        student=student,
        feature="job_explanation",
        operation=lambda: JobAIService(ai_service).explain(
            resume_text=resume_text,
            job_description=job.description,
            matched_skills=matched_skills,
            missing_skills=missing_skills,
            scores=scores,
        ),
    )
    if isinstance(execution, JSONResponse):
        return execution

    data, provider_result = execution
    return JobExplanationResponse(
        **data.model_dump(),
        resume_id=resume.id,
        job_id=job.id,
        matched_skills=matched_skills,
        missing_skills=missing_skills,
        skill_match=saved_match.skill_match,
        semantic_match=saved_match.semantic_match,
        final_match=saved_match.final_match,
        provider=provider_result.provider,
        model=provider_result.model,
        usage=_usage_metadata(provider_result),
    )


@router.post(
    "/resumes/{resume_id}/career-insights",
    response_model=CareerInsightsResponse,
    responses=AI_ERROR_RESPONSES,
)
async def generate_career_insights(
    resume_id: int,
    payload: CareerInsightsRequest,
    request: Request,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    if not payload.consent_to_external_processing:
        return error_response(
            400,
            "consent_required",
            "Explicit consent is required before sending resume data to the configured AI provider.",
        )

    resume = _student_resume(db, student, resume_id)
    if resume is None:
        return error_response(404, "resume_not_found", "Resume not found.")
    resume_input = _resume_input(resume)
    if resume_input is None:
        return error_response(
            422,
            "resume_text_unavailable",
            "This resume has no extractable text to analyze.",
        )
    resume_text, skills = resume_input
    saved_matches = (
        db.query(MatchResult)
        .options(joinedload(MatchResult.job))
        .filter(
            MatchResult.user_id == student.id,
            MatchResult.resume_id == resume.id,
        )
        .order_by(MatchResult.final_match.desc(), MatchResult.updated_at.desc())
        .limit(5)
        .all()
    )
    match_context = [
        {
            "job_title": match.job.title if match.job else "",
            "company": match.job.company if match.job else None,
            "final_match": match.final_match,
            "matched_skills": _json_string_list(match.matched_skills),
            "missing_skills": _json_string_list(match.missing_skills),
        }
        for match in saved_matches
    ]
    ai_service = get_ai_service(request)
    if ai_service is None:
        return error_response(503, "ai_not_configured", "AI features are not configured.")
    execution = await _execute_feature(
        request=request,
        db=db,
        student=student,
        feature="career_insights",
        operation=lambda: CareerAIService(ai_service).generate_insights(
            resume_text=resume_text,
            extracted_skills=skills,
            saved_matches=match_context,
        ),
    )
    if isinstance(execution, JSONResponse):
        return execution

    data, provider_result = execution
    return CareerInsightsResponse(
        **data.model_dump(),
        resume_id=resume.id,
        provider=provider_result.provider,
        model=provider_result.model,
        usage=_usage_metadata(provider_result),
    )
