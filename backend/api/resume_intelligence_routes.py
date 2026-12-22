import logging
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ai.providers.base import ProviderResult
from ai.schemas.ai_responses import ResumeAnalysisRequest
from api.ai_routes import (
    AI_ERROR_RESPONSES,
    _execute_feature,
    _usage_metadata,
    error_response,
    get_ai_service,
)
from auth import get_db, require_student
from models import (
    Resume,
    ResumeIntelligenceReport,
    ResumeSuggestionDecision,
    User,
)
from resume_intelligence.schemas import (
    ResumeHistoryItem,
    ResumeImprovementSuggestion,
    ResumeIntelligenceData,
    ResumeIntelligenceResponse,
    ResumeSuggestionDecisionRequest,
)
from resume_intelligence.service import (
    ANALYSIS_VERSION,
    ResumeIntelligenceService,
)
from resume_intelligence.repository import (
    ResumeIntelligenceDataError,
    load_saved_matches,
    load_string_list,
)

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/resume-intelligence",
    tags=["Resume intelligence"],
)


@router.post(
    "/{resume_id}/analyze",
    response_model=ResumeIntelligenceResponse,
    responses=AI_ERROR_RESPONSES,
)
async def analyze_resume_intelligence(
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
    resume = _student_resume(db, student.id, resume_id)
    if resume is None:
        return error_response(404, "resume_not_found", "Resume not found.")
    resume_text = (resume.extracted_text or "").strip()
    if not resume_text:
        return error_response(
            422,
            "resume_text_unavailable",
            "This resume has no extractable text to analyze.",
        )
    try:
        known_skills = load_string_list(resume.skills, "resume skills")
        saved_matches = load_saved_matches(db, student.id, resume.id)
    except ResumeIntelligenceDataError:
        logger.exception("Stored resume intelligence input is invalid")
        return error_response(
            422,
            "stored_resume_data_invalid",
            "The stored resume or match data could not be analyzed.",
        )

    ai_service = get_ai_service(request)
    if ai_service is None:
        return error_response(503, "ai_not_configured", "AI features are not configured.")
    execution = await _execute_feature(
        request=request,
        db=db,
        student=student,
        feature="resume_intelligence",
        operation=lambda: ResumeIntelligenceService(ai_service).analyze(
            resume_text=resume_text,
            known_skills=known_skills,
            saved_matches=saved_matches,
        ),
    )
    if isinstance(execution, JSONResponse):
        return execution

    data, provider_result = execution
    report = ResumeIntelligenceReport(
        user_id=student.id,
        resume_id=resume.id,
        analysis_version=ANALYSIS_VERSION,
        provider=provider_result.provider,
        model=provider_result.model,
        report_json=data.model_dump_json(),
        input_tokens=provider_result.input_tokens,
        output_tokens=provider_result.output_tokens,
    )
    try:
        db.add(report)
        db.commit()
        db.refresh(report)
    except SQLAlchemyError:
        db.rollback()
        logger.error(
            "Could not store a resume intelligence report for user %s, resume %s",
            student.id,
            resume.id,
        )
        return error_response(
            500,
            "report_save_failed",
            "The analysis completed but its report could not be saved.",
        )
    return _response(report, data, {})


@router.get(
    "/{resume_id}/report",
    response_model=ResumeIntelligenceResponse,
    responses={404: AI_ERROR_RESPONSES[404], 500: AI_ERROR_RESPONSES[500]},
)
def get_resume_intelligence_report(
    resume_id: int,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    resume = _student_resume(db, student.id, resume_id)
    if resume is None:
        return error_response(404, "resume_not_found", "Resume not found.")
    report = _latest_report(db, student.id, resume.id)
    if report is None:
        return error_response(404, "report_not_found", "No analysis report is available.")
    data = _report_data(report)
    if isinstance(data, JSONResponse):
        return data
    return _response(report, data, _decisions(db, report.id, student.id))


@router.get(
    "/{resume_id}/history",
    response_model=list[ResumeHistoryItem],
    responses={404: AI_ERROR_RESPONSES[404]},
)
def get_resume_intelligence_history(
    resume_id: int,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    resume = _student_resume(db, student.id, resume_id)
    if resume is None:
        return error_response(404, "resume_not_found", "Resume not found.")
    reports = (
        db.query(ResumeIntelligenceReport)
        .filter(
            ResumeIntelligenceReport.user_id == student.id,
            ResumeIntelligenceReport.resume_id == resume.id,
        )
        .order_by(ResumeIntelligenceReport.created_at.desc())
        .limit(50)
        .all()
    )
    items = []
    for report in reports:
        data = _report_data(report)
        if isinstance(data, JSONResponse):
            return data
        items.append(
            ResumeHistoryItem(
                report_id=report.id,
                resume_id=report.resume_id,
                analysis_version=report.analysis_version,
                created_at=report.created_at,
                overall_score=data.quality.overall_score,
            )
        )
    return items


@router.post(
    "/reports/{report_id}/suggestions/{suggestion_id}/decision",
    response_model=ResumeImprovementSuggestion,
    responses={
        404: AI_ERROR_RESPONSES[404],
        422: AI_ERROR_RESPONSES[422],
        500: AI_ERROR_RESPONSES[500],
    },
)
def decide_resume_suggestion(
    report_id: int,
    suggestion_id: UUID,
    payload: ResumeSuggestionDecisionRequest,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    report = (
        db.query(ResumeIntelligenceReport)
        .filter(
            ResumeIntelligenceReport.id == report_id,
            ResumeIntelligenceReport.user_id == student.id,
        )
        .first()
    )
    if report is None:
        return error_response(404, "report_not_found", "Analysis report not found.")
    data = _report_data(report)
    if isinstance(data, JSONResponse):
        return data
    suggestion = next(
        (
            item
            for item in data.improvements
            if item.suggestion_id == str(suggestion_id)
        ),
        None,
    )
    if suggestion is None:
        return error_response(
            404,
            "suggestion_not_found",
            "Improvement suggestion not found in this report.",
        )

    decision = (
        db.query(ResumeSuggestionDecision)
        .filter(
            ResumeSuggestionDecision.report_id == report.id,
            ResumeSuggestionDecision.suggestion_id == str(suggestion_id),
            ResumeSuggestionDecision.user_id == student.id,
        )
        .first()
    )
    if decision is None:
        decision = ResumeSuggestionDecision(
            report_id=report.id,
            user_id=student.id,
            suggestion_id=str(suggestion_id),
            decision=payload.decision,
        )
        db.add(decision)
    else:
        decision.decision = payload.decision
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        logger.error(
            "Could not store a resume suggestion decision for report %s",
            report.id,
        )
        return error_response(
            500,
            "suggestion_decision_save_failed",
            "The suggestion decision could not be saved.",
        )

    return suggestion.model_copy(update={"decision": payload.decision})


@router.get(
    "/reports/{report_id}",
    response_model=ResumeIntelligenceResponse,
    responses={404: AI_ERROR_RESPONSES[404], 500: AI_ERROR_RESPONSES[500]},
)
def get_resume_intelligence_report_by_id(
    report_id: int,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    report = (
        db.query(ResumeIntelligenceReport)
        .filter(
            ResumeIntelligenceReport.id == report_id,
            ResumeIntelligenceReport.user_id == student.id,
        )
        .first()
    )
    if report is None:
        return error_response(404, "report_not_found", "Analysis report not found.")
    data = _report_data(report)
    if isinstance(data, JSONResponse):
        return data
    return _response(report, data, _decisions(db, report.id, student.id))


def _student_resume(db: Session, user_id: int, resume_id: int) -> Resume | None:
    return (
        db.query(Resume)
        .filter(Resume.id == resume_id, Resume.user_id == user_id)
        .first()
    )


def _latest_report(
    db: Session,
    user_id: int,
    resume_id: int,
) -> ResumeIntelligenceReport | None:
    return (
        db.query(ResumeIntelligenceReport)
        .filter(
            ResumeIntelligenceReport.user_id == user_id,
            ResumeIntelligenceReport.resume_id == resume_id,
        )
        .order_by(ResumeIntelligenceReport.created_at.desc())
        .first()
    )


def _report_data(
    report: ResumeIntelligenceReport,
) -> ResumeIntelligenceData | JSONResponse:
    try:
        return ResumeIntelligenceData.model_validate_json(report.report_json)
    except (ValidationError, ValueError):
        logger.error(
            "Stored resume intelligence report %s failed schema validation",
            report.id,
        )
        return error_response(
            500,
            "stored_report_invalid",
            "The stored analysis report could not be read.",
        )


def _decisions(
    db: Session,
    report_id: int,
    user_id: int,
) -> dict[str, str]:
    return {
        decision.suggestion_id: decision.decision
        for decision in db.query(ResumeSuggestionDecision)
        .filter(
            ResumeSuggestionDecision.report_id == report_id,
            ResumeSuggestionDecision.user_id == user_id,
        )
        .all()
    }


def _response(
    report: ResumeIntelligenceReport,
    data: ResumeIntelligenceData,
    decisions: dict[str, str],
) -> ResumeIntelligenceResponse:
    improvements = [
        item.model_copy(update={"decision": decisions.get(item.suggestion_id)})
        for item in data.improvements
    ]
    response_data = data.model_dump()
    response_data["improvements"] = improvements
    return ResumeIntelligenceResponse(
        **response_data,
        report_id=report.id,
        resume_id=report.resume_id,
        analysis_version=report.analysis_version,
        created_at=report.created_at,
        provider=report.provider,
        model=report.model,
        usage=_usage_metadata(
            ProviderResult(
                text="",
                provider=report.provider,
                model=report.model,
                input_tokens=report.input_tokens,
                output_tokens=report.output_tokens,
            )
        ),
    )


