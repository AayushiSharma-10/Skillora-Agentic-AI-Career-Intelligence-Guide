import asyncio
import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ai.usage import start_usage_log
from ai.usage import finish_usage_log
from api.ai_routes import get_ai_service
from auth import get_db, require_student
from models import Job, Resume, User
from orchestration.schemas import (
    OrchestrationResponse,
    SpecialistResult,
)
from orchestration.service import CareerOrchestrator
from orchestration.schemas import OrchestrationRequest

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/career-orchestrator", tags=["Career orchestration"])


def _error(status: int, code: str, message: str):
    return JSONResponse(status_code=status, content={"code": code, "message": message})


@router.post("/chat", response_model=OrchestrationResponse)
async def orchestrated_chat(
    payload: OrchestrationRequest,
    request: Request,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    if not payload.consent_to_external_processing:
        return _error(
            400,
            "consent_required",
            "Explicit consent is required before orchestration uses career data.",
        )

    ai_settings = getattr(request.app.state, "ai_settings", None)
    ai_service = get_ai_service(request)
    if ai_settings is None or ai_service is None or not ai_settings.is_configured:
        return _error(
            503,
            "ai_not_configured",
            "AI features are not configured.",
        )

    if payload.resume_id is not None:
        resume = (
            db.query(Resume)
            .filter(
                Resume.id == payload.resume_id,
                Resume.user_id == student.id,
            )
            .first()
        )
        if resume is None:
            return _error(404, "resume_not_found", "Resume not found.")
    if payload.job_id is not None:
        job = db.query(Job).filter(Job.id == payload.job_id).first()
        if job is None:
            return _error(404, "job_not_found", "Job not found.")

    usage = start_usage_log(
        db,
        student,
        ai_settings,
        "career_orchestrator",
    )
    if usage is None:
        return _error(
            429,
            "ai_usage_limit",
            "The AI request limit has been reached.",
        )

    orchestrator = CareerOrchestrator(
        db=db,
        student=student,
        ai_service=ai_service,
        resume_id=payload.resume_id,
        job_id=payload.job_id,
    )
    try:
        result = await asyncio.wait_for(orchestrator.run(payload.message.strip()), timeout=30)
    except asyncio.TimeoutError:
        finish_usage_log(
            db,
            usage.id,
            status="error",
            error_code="orchestration_timeout",
        )
        return _error(
            504,
            "orchestration_timeout",
            "The orchestration workflow timed out.",
        )
    except Exception as exc:
        logger.exception("Career orchestration failed")
        finish_usage_log(
            db,
            usage.id,
            status="error",
            error_code="orchestration_failed",
        )
        return _error(
            502,
            "orchestration_failed",
            "The orchestration workflow could not complete.",
        )

    from ai.providers.base import ProviderResult

    finish_usage_log(
        db,
        usage.id,
        result=ProviderResult(
            text=result["final_message"],
            provider=ai_settings.provider,
            model=ai_settings.model,
            input_tokens=min(len(payload.message.strip()), 8000),
            output_tokens=min(len(result["final_message"]), 4000),
        ),
    )
    return OrchestrationResponse(
        request_id=result["request_id"],
        conversation_id=payload.conversation_id,
        intent=result["intent"],
        selected_specialists=result["specialists"],
        specialist_results=[
            SpecialistResult.model_validate(item)
            for item in result["specialist_results"]
        ],
        memory_candidates=result["memory_candidates"],
        message=result["final_message"],
        partial_result=result["partial_result"],
    )
