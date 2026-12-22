import asyncio
import json
import logging
import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ai.config import AISettings
from ai.errors import AIServiceError
from ai.schemas.ai_responses import AIErrorResponse, AIUsageMetadata
from ai.services.ai_service import AIService
from ai.usage import finish_usage_log, start_usage_log
from agent.agent_config import AgentSettings
from agent.career_tools import create_career_tool_registry
from agent.orchestrator import (
    AgentRunState,
    CareerAgentOrchestrator,
    ResumeOption,
)
from agent.schemas import (
    AgentChatRequest,
    AgentChatResponse,
    AgentHealthResponse,
    AgentToolActivity,
)
from agent.tool_registry import ToolExecutionContext, ToolRegistry
from auth import get_db, require_student
from models import AgentConversation, Job, Resume, User

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/agent", tags=["Career agent"])
DEFAULT_REGISTRY = create_career_tool_registry()


def _error_response(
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


def _settings(request: Request) -> AgentSettings | None:
    return getattr(request.app.state, "agent_settings", None)


def _ai_settings(request: Request) -> AISettings | None:
    return getattr(request.app.state, "ai_settings", None)


def _ai_service(request: Request) -> AIService | None:
    return getattr(request.app.state, "ai_service", None)


def _registry(request: Request) -> ToolRegistry:
    return getattr(request.app.state, "agent_registry", DEFAULT_REGISTRY)


def _load_history(conversation: AgentConversation) -> list[dict[str, str]]:
    try:
        history = json.loads(conversation.history_json)
    except json.JSONDecodeError as exc:
        raise RuntimeError("Stored agent conversation history is invalid") from exc
    if not isinstance(history, list):
        raise RuntimeError("Stored agent conversation history is invalid")
    validated = []
    for item in history:
        if (
            not isinstance(item, dict)
            or item.get("role") not in {"user", "assistant"}
            or not isinstance(item.get("content"), str)
        ):
            raise RuntimeError("Stored agent conversation history is invalid")
        validated.append({"role": item["role"], "content": item["content"]})
    return validated


def _save_conversation(
    db: Session,
    *,
    conversation: AgentConversation | None,
    student: User,
    history: list[dict[str, str]],
    user_message: str,
    assistant_message: str,
    settings: AgentSettings,
) -> AgentConversation:
    retained_history = history + [
        {"role": "user", "content": user_message},
        {"role": "assistant", "content": assistant_message},
    ]
    pair_limit = max(1, settings.max_history_messages // 2)
    retained_history = retained_history[-(pair_limit * 2) :]
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=settings.conversation_retention_days)
    serialized = json.dumps(
        retained_history,
        ensure_ascii=True,
        separators=(",", ":"),
    )
    if conversation is None:
        conversation = AgentConversation(
            user_id=student.id,
            history_json=serialized,
            created_at=now,
            updated_at=now,
            expires_at=expires_at,
        )
        db.add(conversation)
    else:
        conversation.history_json = serialized
        conversation.updated_at = now
        conversation.expires_at = expires_at
    db.commit()
    db.refresh(conversation)
    return conversation


def _duration_ms(started_at: float) -> int:
    return max(0, int((time.monotonic() - started_at) * 1000))


def _finish_agent_usage(
    db: Session,
    usage_id: int,
    state: AgentRunState,
    ai_service: AIService,
    *,
    started_at: float,
    status: str,
    execution_status: str,
    error_code: str | None = None,
) -> None:
    finish_usage_log(
        db,
        usage_id,
        result=ai_service.usage_result(),
        error_code=error_code,
        status=status,
        execution_status=execution_status,
        iteration_count=state.iterations,
        tool_call_count=state.tool_call_count,
        duration_ms=_duration_ms(started_at),
    )


@router.get("/health", response_model=AgentHealthResponse)
def agent_health(
    request: Request,
    student: User = Depends(require_student),
) -> AgentHealthResponse:
    del student
    settings = _settings(request)
    ai_settings = _ai_settings(request)
    enabled = settings.enabled if settings is not None else False
    configured = bool(ai_settings and ai_settings.is_configured)
    status = (
        "disabled"
        if not enabled
        else "ready"
        if configured and _ai_service(request) is not None
        else "not_configured"
    )
    return AgentHealthResponse(
        status=status,
        enabled=enabled,
        provider_configured=configured,
        tool_count=len(_registry(request).names),
    )


@router.get("/tools")
def agent_tools(
    request: Request,
    student: User = Depends(require_student),
):
    del student
    return {"tools": _registry(request).catalog()}


@router.post(
    "/chat",
    response_model=AgentChatResponse,
    responses={
        400: {"model": AIErrorResponse},
        404: {"model": AIErrorResponse},
        413: {"model": AIErrorResponse},
        422: {"model": AIErrorResponse},
        429: {"model": AIErrorResponse},
        502: {"model": AIErrorResponse},
        503: {"model": AIErrorResponse},
        504: {"model": AIErrorResponse},
    },
)
async def career_agent_chat(
    payload: AgentChatRequest,
    request: Request,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    settings = _settings(request)
    ai_settings = _ai_settings(request)
    ai_service = _ai_service(request)
    if settings is None or not settings.enabled:
        return _error_response(503, "agent_disabled", "The career agent is disabled.")
    if not payload.consent_to_external_processing:
        return _error_response(
            400,
            "consent_required",
            "Explicit consent is required before sending your message or career data to the configured AI provider.",
        )
    if ai_settings is None or ai_service is None or not ai_settings.is_configured:
        return _error_response(
            503,
            "ai_not_configured",
            "AI features are not configured.",
        )

    message = payload.message.strip()
    if not message:
        return _error_response(400, "message_required", "A message is required.")
    if len(message) > settings.max_input_length:
        return _error_response(
            413,
            "agent_input_too_long",
            "The message exceeds the configured career-agent input limit.",
        )

    now = datetime.now(timezone.utc)
    expired_count = (
        db.query(AgentConversation)
        .filter(AgentConversation.expires_at <= now)
        .delete(synchronize_session=False)
    )
    if expired_count:
        db.commit()

    conversation = None
    history: list[dict[str, str]] = []
    if payload.conversation_id is not None:
        conversation = (
            db.query(AgentConversation)
            .filter(
                AgentConversation.id == payload.conversation_id,
                AgentConversation.user_id == student.id,
                AgentConversation.expires_at > now,
            )
            .first()
        )
        if conversation is None:
            return _error_response(
                404,
                "conversation_not_found",
                "Conversation not found.",
            )
        history = _load_history(conversation)

    resume_rows = (
        db.query(Resume.id, Resume.resume_number)
        .filter(Resume.user_id == student.id)
        .order_by(Resume.resume_number.asc())
        .all()
    )
    resume_options = [
        ResumeOption(id=resume_id, resume_number=resume_number)
        for resume_id, resume_number in resume_rows
    ]
    if payload.resume_id is not None and not any(
        resume.id == payload.resume_id for resume in resume_options
    ):
        return _error_response(404, "resume_not_found", "Resume not found.")
    if payload.job_id is not None:
        selected_job = db.query(Job.id).filter(Job.id == payload.job_id).first()
        if selected_job is None:
            return _error_response(404, "job_not_found", "Job not found.")

    usage = start_usage_log(db, student, ai_settings, "career_agent")
    if usage is None:
        return _error_response(
            429,
            "ai_usage_limit",
            "The AI request limit has been reached. Try again later.",
        )

    state = AgentRunState()
    started_at = time.monotonic()
    context = ToolExecutionContext(
        db=db,
        student=student,
        ai_service=AIService(
            ai_service.provider,
            ai_settings,
            token_budget=settings.max_token_budget,
        ),
        selected_resume_id=payload.resume_id,
        selected_job_id=payload.job_id,
        max_output_length=settings.max_output_length,
    )
    orchestrator = CareerAgentOrchestrator(
        ai_service=context.ai_service,
        registry=_registry(request),
        settings=settings,
    )
    try:
        run_result = await asyncio.wait_for(
            orchestrator.run(
                message=message,
                history=history,
                context=context,
                resume_options=resume_options,
                state=state,
            ),
            timeout=settings.max_execution_seconds,
        )
    except asyncio.TimeoutError:
        _finish_agent_usage(
            db,
            usage.id,
            state,
            context.ai_service,
            started_at=started_at,
            status="limit",
            execution_status="limit_reached",
            error_code="execution_timeout",
        )
        assistant_message = (
            "I reached the execution time limit before completing this request. "
            "Please try again with a narrower question."
        )
        conversation = _save_conversation(
            db,
            conversation=conversation,
            student=student,
            history=history,
            user_message=message,
            assistant_message=assistant_message,
            settings=settings,
        )
        return AgentChatResponse(
            conversation_id=conversation.id,
            message=assistant_message,
            status="limit_reached",
            iterations=state.iterations,
            tool_call_count=state.tool_call_count,
            tool_activities=[
                AgentToolActivity(**activity) for activity in state.activities
            ],
            usage=AIUsageMetadata(
                input_tokens=context.ai_service.input_tokens_used,
                output_tokens=context.ai_service.output_tokens_used,
            ),
        )
    except AIServiceError as exc:
        _finish_agent_usage(
            db,
            usage.id,
            state,
            context.ai_service,
            started_at=started_at,
            status="error",
            execution_status="error",
            error_code=exc.code,
        )
        logger.warning("Career agent failed with %s", exc.code)
        headers = (
            {"Retry-After": str(exc.retry_after)}
            if exc.retry_after is not None
            else None
        )
        return _error_response(
            exc.status_code,
            exc.code,
            exc.public_message,
            headers=headers,
        )

    _finish_agent_usage(
        db,
        usage.id,
        state,
        context.ai_service,
        started_at=started_at,
        status="success" if run_result.status == "completed" else "limit",
        execution_status=run_result.status,
        error_code=None if run_result.status == "completed" else "execution_limit",
    )
    conversation = _save_conversation(
        db,
        conversation=conversation,
        student=student,
        history=history,
        user_message=message,
        assistant_message=run_result.message,
        settings=settings,
    )
    return AgentChatResponse(
        conversation_id=conversation.id,
        message=run_result.message,
        status=run_result.status,
        iterations=state.iterations,
        tool_call_count=state.tool_call_count,
        tool_activities=[AgentToolActivity(**activity) for activity in state.activities],
        usage=AIUsageMetadata(
            input_tokens=context.ai_service.input_tokens_used,
            output_tokens=context.ai_service.output_tokens_used,
        ),
    )
