import json
import logging

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from ai.services.ai_service import redact_resume_contact_details
from api.ai_routes import (
    AI_ERROR_RESPONSES,
    _execute_feature,
    error_response,
    get_ai_service,
)
from auth import get_db, require_student
from job_intelligence.repository import (
    JobIntelligenceDataError,
    load_current_analysis,
    job_skill_tags,
    job_source_fingerprint,
    parse_job_analysis,
    save_job_analysis,
)
from job_intelligence.schemas import (
    AIUsageMetadata,
    DeterministicMatchSnapshot,
    JobAnalysisDraft,
    JobAnalysisRequest,
    JobAnalysisResponse,
    JobComparisonItem,
    JobComparisonRequest,
    JobComparisonResponse,
    JobRecordFields,
    JobRecommendationItem,
    JobRecommendationResponse,
    JobSuitabilityRequest,
    JobSuitabilityGeneration,
    JobSuitabilityResponse,
)
from job_intelligence.service import (
    ANALYSIS_VERSION,
    JobIntelligenceService,
)
from models import Job, JobIntelligenceAnalysis, MatchResult, Resume, User

router = APIRouter(
    prefix="/job-intelligence",
    tags=["Job intelligence"],
)
logger = logging.getLogger(__name__)


def _job_fields(job: Job) -> JobRecordFields:
    return JobRecordFields(
        job_id=job.id,
        title=job.title,
        company=job.company,
        location=job.location,
        work_type=job.work_type,
        salary_range=job.salary_range,
        skill_tags=job_skill_tags(job),
    )


def _student_job(db: Session, job_id: int) -> Job | None:
    return db.query(Job).filter(Job.id == job_id).first()


def _student_resume(db: Session, student_id: int, resume_id: int) -> Resume | None:
    return (
        db.query(Resume)
        .filter(Resume.id == resume_id, Resume.user_id == student_id)
        .first()
    )


def _cached_analysis(
    db: Session, job: Job
) -> tuple[JobIntelligenceAnalysis | None, JobAnalysisDraft | None]:
    return load_current_analysis(db, job, ANALYSIS_VERSION)


def _analysis_response(
    job: Job,
    record: JobIntelligenceAnalysis,
    data: JobAnalysisDraft,
) -> JobAnalysisResponse:
    if record.created_at is None:
        raise JobIntelligenceDataError("Stored job analysis has no creation time.")
    return JobAnalysisResponse(
        **data.model_dump(),
        job=_job_fields(job),
        analysis_version=record.analysis_version,
        created_at=record.created_at.isoformat(),
        provider=record.provider,
        model=record.model,
        usage={
            "input_tokens": record.input_tokens,
            "output_tokens": record.output_tokens,
        },
    )


def _string_list(value: str | None, field: str) -> list[str]:
    try:
        parsed = json.loads(value or "[]")
    except json.JSONDecodeError as exc:
        raise JobIntelligenceDataError(f"Stored {field} data is invalid.") from exc
    if not isinstance(parsed, list) or not all(isinstance(item, str) for item in parsed):
        raise JobIntelligenceDataError(f"Stored {field} data is invalid.")
    return parsed


def _saved_match(
    db: Session,
    student_id: int,
    resume_id: int,
    job_id: int,
) -> MatchResult | None:
    return (
        db.query(MatchResult)
        .filter(
            MatchResult.user_id == student_id,
            MatchResult.resume_id == resume_id,
            MatchResult.job_id == job_id,
        )
        .first()
    )


def _match_snapshot(match: MatchResult) -> DeterministicMatchSnapshot:
    return DeterministicMatchSnapshot(
        match_id=match.id,
        skill_match=match.skill_match,
        semantic_match=match.semantic_match,
        final_match=match.final_match,
        matched_skills=_string_list(match.matched_skills, "matched skills"),
        missing_skills=_string_list(match.missing_skills, "missing skills"),
    )


def _stored_data_error() -> JSONResponse:
    return error_response(
        422,
        "stored_job_data_invalid",
        "Stored job or match data could not be analyzed.",
    )


@router.post(
    "/jobs/{job_id}/analyze",
    response_model=JobAnalysisResponse,
    responses=AI_ERROR_RESPONSES,
)
async def analyze_job_description(
    job_id: int,
    payload: JobAnalysisRequest,
    request: Request,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    if not payload.consent_to_external_processing:
        return error_response(
            400,
            "consent_required",
            "Explicit consent is required before sending job data to the configured AI provider.",
        )
    job = _student_job(db, job_id)
    if job is None:
        return error_response(404, "job_not_found", "Job not found.")
    try:
        cached_record, cached_data = _cached_analysis(db, job)
        if cached_record is not None and cached_data is not None:
            return _analysis_response(job, cached_record, cached_data)
        source_fingerprint = job_source_fingerprint(job)
    except JobIntelligenceDataError:
        return _stored_data_error()

    ai_service = get_ai_service(request)
    if ai_service is None:
        return error_response(503, "ai_not_configured", "AI features are not configured.")
    execution = await _execute_feature(
        request=request,
        db=db,
        student=student,
        feature="job_intelligence",
        operation=lambda: JobIntelligenceService(ai_service).analyze(
            description=job.description
        ),
    )
    if isinstance(execution, JSONResponse):
        return execution

    data, provider_result = execution
    try:
        record = save_job_analysis(
            db,
            job,
            data,
            provider_result,
            ANALYSIS_VERSION,
            source_fingerprint,
        )
        stored_data = parse_job_analysis(record.analysis_json)
        return _analysis_response(job, record, stored_data)
    except JobIntelligenceDataError:
        db.rollback()
        return _stored_data_error()
    except SQLAlchemyError:
        db.rollback()
        return error_response(
            500,
            "analysis_save_failed",
            "The analysis completed but could not be saved.",
        )


@router.get(
    "/jobs/{job_id}/analysis",
    response_model=JobAnalysisResponse,
    responses={
        404: AI_ERROR_RESPONSES[404],
        422: AI_ERROR_RESPONSES[422],
        500: AI_ERROR_RESPONSES[500],
    },
)
def get_job_analysis(
    job_id: int,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    del student
    job = _student_job(db, job_id)
    if job is None:
        return error_response(404, "job_not_found", "Job not found.")
    try:
        record, data = _cached_analysis(db, job)
    except JobIntelligenceDataError:
        return _stored_data_error()
    if record is None or data is None:
        return error_response(
            404,
            "analysis_not_found",
            "No current job analysis is available.",
        )
    try:
        return _analysis_response(job, record, data)
    except JobIntelligenceDataError:
        return _stored_data_error()


@router.post(
    "/jobs/{job_id}/suitability",
    response_model=JobSuitabilityResponse,
    responses=AI_ERROR_RESPONSES,
)
async def assess_job_suitability(
    job_id: int,
    payload: JobSuitabilityRequest,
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
    job = _student_job(db, job_id)
    if job is None:
        return error_response(404, "job_not_found", "Job not found.")
    resume = _student_resume(db, student.id, payload.resume_id)
    if resume is None:
        return error_response(404, "resume_not_found", "Resume not found.")
    resume_text = redact_resume_contact_details((resume.extracted_text or "").strip())
    if not resume_text:
        return error_response(
            422,
            "resume_text_unavailable",
            "This resume has no extractable text to assess.",
        )
    try:
        _, analysis = _cached_analysis(db, job)
    except JobIntelligenceDataError:
        return _stored_data_error()

    ai_service = get_ai_service(request)
    if ai_service is None:
        return error_response(503, "ai_not_configured", "AI features are not configured.")

    async def assess():
        analysis_data, suitability_data, provider_result = await JobIntelligenceService(
            ai_service
        ).assess(
            description=job.description,
            resume_text=resume_text,
            analysis=analysis,
        )
        return (
            JobSuitabilityGeneration(
                job_analysis=analysis_data,
                suitability=suitability_data,
            ),
            provider_result,
        )

    execution = await _execute_feature(
        request=request,
        db=db,
        student=student,
        feature="job_suitability",
        operation=assess,
    )
    if isinstance(execution, JSONResponse):
        return execution

    generated, provider_result = execution
    suitability = generated.suitability
    try:
        job_fields = _job_fields(job)
        match = _saved_match(db, student.id, resume.id, job.id)
        match_snapshot = _match_snapshot(match) if match is not None else None
    except JobIntelligenceDataError:
        return _stored_data_error()
    except SQLAlchemyError:
        db.rollback()
        logger.exception(
            "Could not retrieve a saved match for student %s, resume %s, job %s",
            student.id,
            resume.id,
            job.id,
        )
        return error_response(
            500,
            "saved_match_read_failed",
            "The analysis completed but saved match data could not be read.",
        )

    return JobSuitabilityResponse(
        **suitability.model_dump(),
        job=job_fields,
        resume_id=resume.id,
        deterministic_match=match_snapshot,
        provider=provider_result.provider,
        model=provider_result.model,
        usage=AIUsageMetadata(
            input_tokens=provider_result.input_tokens,
            output_tokens=provider_result.output_tokens,
        ),
    )


@router.post(
    "/compare",
    response_model=JobComparisonResponse,
    responses={
        404: AI_ERROR_RESPONSES[404],
        422: AI_ERROR_RESPONSES[422],
    },
)
def compare_jobs(
    payload: JobComparisonRequest,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    if len(set(payload.job_ids)) != len(payload.job_ids):
        return error_response(422, "duplicate_jobs", "Each compared job must be unique.")
    jobs_by_id = {
        job.id: job
        for job in db.query(Job).filter(Job.id.in_(payload.job_ids)).all()
    }
    if len(jobs_by_id) != len(payload.job_ids):
        return error_response(404, "job_not_found", "One or more jobs were not found.")
    if payload.resume_id is not None and _student_resume(
        db, student.id, payload.resume_id
    ) is None:
        return error_response(404, "resume_not_found", "Resume not found.")

    items = []
    for job_id in payload.job_ids:
        job = jobs_by_id[job_id]
        try:
            record, analysis = _cached_analysis(db, job)
            match = (
                _saved_match(db, student.id, payload.resume_id, job.id)
                if payload.resume_id is not None
                else None
            )
            snapshot = _match_snapshot(match) if match is not None else None
        except JobIntelligenceDataError:
            return _stored_data_error()
        items.append(
            JobComparisonItem(
                job=_job_fields(job),
                saved_match=snapshot,
                analysis=analysis if record is not None else None,
            )
        )
    return JobComparisonResponse(resume_id=payload.resume_id, jobs=items)


@router.get(
    "/recommendations",
    response_model=JobRecommendationResponse,
    responses={
        404: AI_ERROR_RESPONSES[404],
        422: AI_ERROR_RESPONSES[422],
    },
)
def recommend_saved_job_matches(
    resume_id: int = Query(gt=0),
    location: str | None = Query(default=None, max_length=120),
    work_type: str | None = Query(default=None, max_length=100),
    skill: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=10, ge=1, le=50),
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    if _student_resume(db, student.id, resume_id) is None:
        return error_response(404, "resume_not_found", "Resume not found.")

    query = (
        db.query(MatchResult)
        .join(MatchResult.job)
        .options(joinedload(MatchResult.job))
        .filter(
            MatchResult.user_id == student.id,
            MatchResult.resume_id == resume_id,
        )
        .order_by(MatchResult.final_match.desc(), MatchResult.updated_at.desc())
    )
    if location:
        query = query.filter(Job.location.ilike(f"%{location.strip()}%"))
    if work_type:
        query = query.filter(Job.work_type.ilike(work_type.strip()))

    results: list[JobRecommendationItem] = []
    try:
        for match in query.all():
            if match.job is None:
                continue
            if skill:
                tags = job_skill_tags(match.job)
                if skill.casefold() not in {tag.casefold() for tag in tags}:
                    continue
            results.append(
                JobRecommendationItem(
                    job=_job_fields(match.job),
                    saved_match=_match_snapshot(match),
                )
            )
            if len(results) == limit:
                break
    except JobIntelligenceDataError:
        return _stored_data_error()

    return JobRecommendationResponse(
        resume_id=resume_id,
        recommendations=results,
        filters_applied={
            "location": location,
            "work_type": work_type,
            "skill": skill,
        },
    )
