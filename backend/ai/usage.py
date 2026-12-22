from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from ai.config import AISettings
from ai.providers.base import ProviderResult
from models import AIUsageLog, User


def start_usage_log(
    db: Session,
    student: User,
    settings: AISettings,
    feature: str,
) -> AIUsageLog | None:
    # Serialize quota reservations before counting recent requests.
    db.query(User).filter(User.id == student.id).with_for_update().first()
    cutoff = datetime.now(timezone.utc) - timedelta(hours=1)
    recent_usage = (
        db.query(AIUsageLog)
        .filter(AIUsageLog.user_id == student.id, AIUsageLog.created_at >= cutoff)
        .count()
    )
    if recent_usage >= settings.requests_per_hour:
        return None

    usage = AIUsageLog(
        user_id=student.id,
        feature=feature,
        provider=settings.provider,
        model=settings.model,
        status="started",
    )
    db.add(usage)
    db.commit()
    db.refresh(usage)
    return usage


def finish_usage_log(
    db: Session,
    usage_id: int,
    *,
    result: ProviderResult | None = None,
    error_code: str | None = None,
    status: str | None = None,
    execution_status: str | None = None,
    iteration_count: int | None = None,
    tool_call_count: int | None = None,
    duration_ms: int | None = None,
) -> None:
    usage = db.query(AIUsageLog).filter(AIUsageLog.id == usage_id).first()
    if usage is None:
        raise RuntimeError("AI usage log disappeared before completion")
    if result is None:
        usage.status = status or "error"
    else:
        usage.status = status or "success"
        usage.input_tokens = result.input_tokens
        usage.output_tokens = result.output_tokens
    usage.error_code = error_code
    if execution_status is not None:
        usage.execution_status = execution_status
    if iteration_count is not None:
        usage.iteration_count = iteration_count
    if tool_call_count is not None:
        usage.tool_call_count = tool_call_count
    if duration_ms is not None:
        usage.duration_ms = duration_ms
    db.commit()
