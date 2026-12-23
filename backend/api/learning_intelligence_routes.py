import json
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from api.ai_routes import (
    AI_ERROR_RESPONSES,
    _execute_feature,
    error_response,
)
from auth import get_db, require_student
from learning_intelligence.gap_service import build_gap_report
from learning_intelligence.normalization import normalize_skill_name, skill_category
from learning_intelligence.profile_service import build_student_skill_profile
from learning_intelligence.schemas import (
    LearningActivityResponse,
    LearningActivityUpdateRequest,
    LearningInsightsResponse,
    LearningProgressResponse,
    LearningRoadmapCreateRequest,
    LearningRoadmapResponse,
    SkillGapAnalyzeRequest,
    SkillGapReportResponse,
    SkillProfileResponse,
    StudentEvidenceRequest,
)
from learning_intelligence.service import LearningRoadmapService
from models import (
    Job,
    LearningActivity,
    LearningGapReport,
    LearningRoadmap,
    Resume,
    StudentSkillEvidence,
    User,
)

logger = logging.getLogger(__name__)
skill_gap_router = APIRouter(prefix="/skill-gap", tags=["Skill gap intelligence"])
learning_router = APIRouter(prefix="/learning", tags=["Learning intelligence"])


def _owned_resume(db: Session, student_id: int, resume_id: int | None) -> Resume | None:
    if resume_id is None:
        resume = (
            db.query(Resume)
            .filter(Resume.user_id == student_id)
            .order_by(Resume.resume_number.asc())
            .first()
        )
        return resume
    return (
        db.query(Resume)
        .filter(Resume.id == resume_id, Resume.user_id == student_id)
        .first()
    )


def _owned_jobs(db: Session, job_ids: list[int]) -> list[Job] | None:
    if not job_ids:
        return []
    jobs = db.query(Job).filter(Job.id.in_(job_ids)).all()
    if len(jobs) != len(set(job_ids)):
        return None
    by_id = {job.id: job for job in jobs}
    return [by_id[job_id] for job_id in job_ids]


def _json_list(value: str | None) -> list[str]:
    try:
        parsed = json.loads(value or "[]")
    except json.JSONDecodeError:
        return []
    return [item for item in parsed if isinstance(item, str)] if isinstance(parsed, list) else []


def _usage_dict(provider_result) -> dict:
    return {
        "input_tokens": provider_result.input_tokens,
        "output_tokens": provider_result.output_tokens,
    }


@skill_gap_router.get(
    "/profile",
    response_model=SkillProfileResponse,
)
def get_student_skill_profile(
    resume_id: int | None = None,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    resume = None
    if resume_id is not None:
        resume = _owned_resume(db, student.id, resume_id)
        if resume is None:
            return error_response(404, "resume_not_found", "Resume not found.")
    elif resume_id is None:
        resume = _owned_resume(db, student.id, None)
    skills = build_student_skill_profile(db, student.id, resume)
    return SkillProfileResponse(resume_id=resume.id if resume else None, skills=skills)


@skill_gap_router.post(
    "/profile/evidence",
)
def add_student_skill_evidence(
    payload: StudentEvidenceRequest,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    resume = None
    if payload.resume_id is not None:
        resume = _owned_resume(db, student.id, payload.resume_id)
        if resume is None:
            return error_response(404, "resume_not_found", "Resume not found.")

    normalized = normalize_skill_name(payload.skill_name)
    if not normalized:
        return error_response(422, "invalid_skill_name", "Skill name could not be normalized.")
    evidence = StudentSkillEvidence(
        user_id=student.id,
        resume_id=resume.id if resume else None,
        skill_name=payload.skill_name,
        normalized_name=normalized,
        category=payload.category or skill_category(normalized),
        proficiency=payload.proficiency,
        evidence_source="student_entered",
        evidence_description=payload.evidence_description,
        confidence=payload.confidence,
        verification_status="student_entered",
    )
    try:
        db.add(evidence)
        db.commit()
        db.refresh(evidence)
    except SQLAlchemyError:
        db.rollback()
        logger.exception("Could not store student skill evidence")
        return error_response(
            500,
            "skill_evidence_save_failed",
            "The skill evidence could not be saved.",
        )
    return {
        "evidence_id": evidence.id,
        "skill_name": evidence.skill_name,
        "normalized_name": evidence.normalized_name,
        "category": evidence.category,
        "proficiency": evidence.proficiency,
        "verification_status": evidence.verification_status,
    }


@skill_gap_router.post(
    "/analyze",
    response_model=SkillGapReportResponse,
    responses=AI_ERROR_RESPONSES,
)
def analyze_skill_gaps(
    payload: SkillGapAnalyzeRequest,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    if not payload.job_ids and not payload.career_goal:
        return error_response(
            422,
            "target_required",
            "Select at least one existing job or provide a general career goal.",
        )
    if len(set(payload.job_ids)) != len(payload.job_ids):
        return error_response(422, "duplicate_jobs", "Each target job must be unique.")

    resume = None
    if payload.resume_id is not None:
        resume = _owned_resume(db, student.id, payload.resume_id)
        if resume is None:
            return error_response(404, "resume_not_found", "Resume not found.")

    jobs = _owned_jobs(db, payload.job_ids)
    if jobs is None:
        return error_response(404, "job_not_found", "One or more target jobs were not found.")

    profile = build_student_skill_profile(db, student.id, resume)
    report = build_gap_report(
        db,
        student_id=student.id,
        resume=resume,
        profile_skills=profile,
        jobs=jobs,
        career_goal=payload.career_goal,
    )
    record = LearningGapReport(
        user_id=student.id,
        resume_id=resume.id if resume else None,
        target_job_ids_json=json.dumps(payload.job_ids),
        career_goal=payload.career_goal,
        report_json=report.model_dump_json(),
        provider=None,
        model=None,
    )
    try:
        db.add(record)
        db.commit()
        db.refresh(record)
    except SQLAlchemyError:
        db.rollback()
        logger.exception("Could not save skill-gap report")
        return error_response(
            500,
            "gap_report_save_failed",
            "The skill-gap report could not be saved.",
        )
    return SkillGapReportResponse(
        **report.model_dump(),
        report_id=record.id,
        created_at=record.created_at,
        ai_generated=False,
        provider=None,
        model=None,
        usage={"input_tokens": None, "output_tokens": None},
    )


@skill_gap_router.get(
    "/reports/{report_id}",
    response_model=SkillGapReportResponse,
)
def get_skill_gap_report(
    report_id: int,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    record = (
        db.query(LearningGapReport)
        .filter(
            LearningGapReport.id == report_id,
            LearningGapReport.user_id == student.id,
        )
        .first()
    )
    if record is None:
        return error_response(404, "gap_report_not_found", "Skill-gap report not found.")
    try:
        from learning_intelligence.schemas import SkillGapReportData

        data = SkillGapReportData.model_validate_json(record.report_json)
    except Exception:
        logger.exception("Stored skill-gap report is invalid")
        return error_response(
            422,
            "stored_gap_report_invalid",
            "The stored skill-gap report is invalid.",
        )
    return SkillGapReportResponse(
        **data.model_dump(),
        report_id=record.id,
        created_at=record.created_at,
        ai_generated=record.provider is not None,
        provider=record.provider,
        model=record.model,
        usage={"input_tokens": record.input_tokens, "output_tokens": record.output_tokens},
    )


def _activity_response(activity: LearningActivity) -> LearningActivityResponse:
    return LearningActivityResponse(
        activity_id=activity.id,
        roadmap_id=activity.roadmap_id,
        stage=activity.stage,
        skill_name=activity.skill_name,
        learning_objective=activity.learning_objective,
        prerequisites=_json_list(activity.prerequisites_json),
        sequence=activity.sequence,
        practical_exercises=_json_list(activity.practical_exercises_json),
        mini_project=activity.mini_project,
        portfolio_project=activity.portfolio_project,
        estimated_duration=activity.estimated_duration,
        completion_criteria=activity.completion_criteria,
        evidence_required=activity.evidence_required,
        status=activity.status,
        personal_notes=activity.personal_notes,
        project_evidence=activity.project_evidence,
        completed_at=activity.completed_at,
        created_at=activity.created_at,
        updated_at=activity.updated_at,
    )


@learning_router.post(
    "/roadmaps",
    response_model=LearningRoadmapResponse,
    responses=AI_ERROR_RESPONSES,
)
async def create_learning_roadmap(
    payload: LearningRoadmapCreateRequest,
    request: Request,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    if not payload.consent_to_external_processing:
        return error_response(
            400,
            "consent_required",
            "Explicit consent is required before creating an AI learning roadmap.",
        )
    if not payload.gap_report_id and not payload.job_ids and not payload.career_goal:
        return error_response(
            422,
            "roadmap_target_required",
            "Provide a gap report, selected jobs, or a general career goal.",
        )
    if len(set(payload.job_ids)) != len(payload.job_ids):
        return error_response(422, "duplicate_jobs", "Each target job must be unique.")

    gap_record = None
    resume = None
    if payload.gap_report_id:
        gap_record = (
            db.query(LearningGapReport)
            .filter(
                LearningGapReport.id == payload.gap_report_id,
                LearningGapReport.user_id == student.id,
            )
            .first()
        )
        if gap_record is None:
            return error_response(404, "gap_report_not_found", "Skill-gap report not found.")
        if gap_record.resume_id:
            resume = _owned_resume(db, student.id, gap_record.resume_id)
        from learning_intelligence.schemas import SkillGapReportData

        try:
            report_data = SkillGapReportData.model_validate_json(gap_record.report_json)
        except Exception:
            return error_response(
                422,
                "stored_gap_report_invalid",
                "The stored skill-gap report is invalid.",
            )
        report_dict = report_data.model_dump(mode="json")
        job_ids = json.loads(gap_record.target_job_ids_json)
        career_goal = gap_record.career_goal
    else:
        if payload.resume_id:
            resume = _owned_resume(db, student.id, payload.resume_id)
            if resume is None:
                return error_response(404, "resume_not_found", "Resume not found.")
        jobs = _owned_jobs(db, payload.job_ids)
        if jobs is None:
            return error_response(404, "job_not_found", "One or more target jobs were not found.")
        profile = build_student_skill_profile(db, student.id, resume)
        report_data = build_gap_report(
            db,
            student_id=student.id,
            resume=resume,
            profile_skills=profile,
            jobs=jobs,
            career_goal=payload.career_goal,
        )
        report_dict = report_data.model_dump(mode="json")
        job_ids = payload.job_ids
        career_goal = payload.career_goal

    profile = build_student_skill_profile(db, student.id, resume)
    execution = await _execute_feature(
        request=request,
        db=db,
        student=student,
        feature="learning_roadmap",
        operation=lambda: LearningRoadmapService(
            getattr(request.app.state, "ai_service")
        ).generate(
            report=report_dict,
            profile=[item.model_dump(mode="json") for item in profile],
        ),
    )
    if isinstance(execution, JSONResponse):
        return execution
    draft, provider_result = execution

    record = LearningRoadmap(
        user_id=student.id,
        gap_report_id=gap_record.id if gap_record else None,
        resume_id=resume.id if resume else None,
        career_goal=career_goal,
        target_job_ids_json=json.dumps(job_ids),
        roadmap_json=draft.model_dump_json(),
        provider=provider_result.provider,
        model=provider_result.model,
        input_tokens=provider_result.input_tokens,
        output_tokens=provider_result.output_tokens,
    )
    try:
        db.add(record)
        db.flush()
        activities = []
        sequence = 1
        for draft_activity in draft.stages:
            activity = LearningActivity(
                roadmap_id=record.id,
                user_id=student.id,
                stage=draft_activity.stage,
                skill_name=draft_activity.skill_name,
                learning_objective=draft_activity.learning_objective,
                prerequisites_json=json.dumps(draft_activity.prerequisites),
                sequence=sequence,
                practical_exercises_json=json.dumps(draft_activity.practical_exercises),
                mini_project=draft_activity.mini_project,
                portfolio_project=draft_activity.portfolio_project,
                estimated_duration=draft_activity.estimated_duration,
                completion_criteria=draft_activity.completion_criteria,
                evidence_required=draft_activity.evidence_required,
                status="not_started",
            )
            db.add(activity)
            activities.append(activity)
            sequence += 1
        db.commit()
        db.refresh(record)
        for activity in activities:
            db.refresh(activity)
    except SQLAlchemyError:
        db.rollback()
        logger.exception("Could not save learning roadmap")
        return error_response(
            500,
            "roadmap_save_failed",
            "The roadmap completed but could not be saved.",
        )

    return LearningRoadmapResponse(
        roadmap_id=record.id,
        gap_report_id=record.gap_report_id,
        resume_id=record.resume_id,
        career_goal=record.career_goal,
        target_job_ids=json.loads(record.target_job_ids_json),
        learning_goal=draft.learning_goal,
        summary=draft.summary,
        limitations=draft.limitations,
        activities=[_activity_response(activity) for activity in activities],
        created_at=record.created_at,
        ai_generated=True,
        provider=record.provider,
        model=record.model,
        usage={"input_tokens": record.input_tokens, "output_tokens": record.output_tokens},
    )


@learning_router.get(
    "/roadmaps",
)
def list_learning_roadmaps(
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    records = (
        db.query(LearningRoadmap)
        .filter(LearningRoadmap.user_id == student.id)
        .order_by(LearningRoadmap.created_at.desc())
        .limit(50)
        .all()
    )
    return {"roadmaps": [
        {
            "roadmap_id": record.id,
            "gap_report_id": record.gap_report_id,
            "career_goal": record.career_goal,
            "target_job_ids": json.loads(record.target_job_ids_json),
            "created_at": record.created_at.isoformat(),
        }
        for record in records
    ]}


def _roadmap_response(db: Session, record: LearningRoadmap) -> LearningRoadmapResponse:
    try:
        from learning_intelligence.schemas import LearningRoadmapDraft

        draft = LearningRoadmapDraft.model_validate_json(record.roadmap_json)
    except Exception:
        raise ValueError("Stored roadmap is invalid")
    activities = (
        db.query(LearningActivity)
        .filter(
            LearningActivity.roadmap_id == record.id,
            LearningActivity.user_id == record.user_id,
        )
        .order_by(LearningActivity.sequence.asc())
        .all()
    )
    return LearningRoadmapResponse(
        roadmap_id=record.id,
        gap_report_id=record.gap_report_id,
        resume_id=record.resume_id,
        career_goal=record.career_goal,
        target_job_ids=json.loads(record.target_job_ids_json),
        learning_goal=draft.learning_goal,
        summary=draft.summary,
        limitations=draft.limitations,
        activities=[_activity_response(activity) for activity in activities],
        created_at=record.created_at,
        ai_generated=record.provider is not None,
        provider=record.provider,
        model=record.model,
        usage={"input_tokens": record.input_tokens, "output_tokens": record.output_tokens},
    )


@learning_router.get(
    "/roadmaps/{roadmap_id}",
    response_model=LearningRoadmapResponse,
)
def get_learning_roadmap(
    roadmap_id: int,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    record = (
        db.query(LearningRoadmap)
        .filter(
            LearningRoadmap.id == roadmap_id,
            LearningRoadmap.user_id == student.id,
        )
        .first()
    )
    if record is None:
        return error_response(404, "roadmap_not_found", "Learning roadmap not found.")
    try:
        return _roadmap_response(db, record)
    except ValueError:
        return error_response(
            422,
            "stored_roadmap_invalid",
            "The stored learning roadmap is invalid.",
        )


@learning_router.patch(
    "/activities/{activity_id}",
    response_model=LearningActivityResponse,
)
def update_learning_activity(
    activity_id: int,
    payload: LearningActivityUpdateRequest,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    activity = (
        db.query(LearningActivity)
        .filter(
            LearningActivity.id == activity_id,
            LearningActivity.user_id == student.id,
        )
        .first()
    )
    if activity is None:
        return error_response(404, "activity_not_found", "Learning activity not found.")
    if payload.status == "completed" and not payload.completion_confirmed:
        return error_response(
            400,
            "completion_confirmation_required",
            "The student must explicitly confirm activity completion.",
        )
    if payload.status == "completed" and not payload.project_evidence and not payload.personal_notes:
        return error_response(
            422,
            "completion_evidence_required",
            "Add project evidence or personal notes before confirming completion.",
        )

    activity.status = payload.status
    activity.personal_notes = payload.personal_notes
    activity.project_evidence = payload.project_evidence
    if payload.status == "completed":
        activity.completed_at = datetime.now(timezone.utc)
        if payload.proficiency:
            existing = (
                db.query(StudentSkillEvidence)
                .filter(
                    StudentSkillEvidence.user_id == student.id,
                    StudentSkillEvidence.normalized_name == normalize_skill_name(activity.skill_name),
                )
                .first()
            )
            if existing is not None:
                existing.proficiency = payload.proficiency
                existing.evidence_source = "student_entered"
                existing.evidence_description = (
                    payload.project_evidence
                    or payload.personal_notes
                    or "Student-confirmed learning activity completion."
                )
                existing.verification_status = "student_entered"
            else:
                db.add(
                    StudentSkillEvidence(
                        user_id=student.id,
                        resume_id=activity.roadmap_id if False else None,
                        skill_name=activity.skill_name,
                        normalized_name=normalize_skill_name(activity.skill_name),
                        category=skill_category(normalize_skill_name(activity.skill_name)),
                        proficiency=payload.proficiency,
                        evidence_source="student_entered",
                        evidence_description=(
                            payload.project_evidence
                            or payload.personal_notes
                            or "Student-confirmed learning activity completion."
                        ),
                        confidence="medium",
                        verification_status="student_entered",
                    )
                )
    else:
        activity.completed_at = None
    try:
        db.commit()
        db.refresh(activity)
    except SQLAlchemyError:
        db.rollback()
        logger.exception("Could not update learning activity")
        return error_response(
            500,
            "activity_update_failed",
            "The learning activity could not be updated.",
        )
    return _activity_response(activity)


@learning_router.get(
    "/progress",
)
def get_learning_progress(
    roadmap_id: int,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    roadmap = (
        db.query(LearningRoadmap)
        .filter(
            LearningRoadmap.id == roadmap_id,
            LearningRoadmap.user_id == student.id,
        )
        .first()
    )
    if roadmap is None:
        return error_response(404, "roadmap_not_found", "Learning roadmap not found.")
    activities = (
        db.query(LearningActivity)
        .filter(
            LearningActivity.roadmap_id == roadmap.id,
            LearningActivity.user_id == student.id,
        )
        .order_by(LearningActivity.sequence.asc())
        .all()
    )
    total = len(activities)
    completed = sum(activity.status == "completed" for activity in activities)
    in_progress = sum(activity.status == "in_progress" for activity in activities)
    not_started = sum(activity.status == "not_started" for activity in activities)
    try:
        from learning_intelligence.schemas import LearningRoadmapDraft

        draft = LearningRoadmapDraft.model_validate_json(roadmap.roadmap_json)
    except Exception:
        return error_response(
            422,
            "stored_roadmap_invalid",
            "The stored learning roadmap is invalid.",
        )
    return LearningProgressResponse(
        roadmap_id=roadmap.id,
        learning_goal=draft.learning_goal,
        total_activities=total,
        completed_activities=completed,
        in_progress_activities=in_progress,
        not_started_activities=not_started,
        completion_percentage=round((completed / total * 100) if total else 0, 2),
        activities=[_activity_response(activity) for activity in activities],
    )


@learning_router.get(
    "/insights",
)
def get_learning_insights(
    roadmap_id: int,
    gap_report_id: int | None = None,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    roadmap = (
        db.query(LearningRoadmap)
        .filter(
            LearningRoadmap.id == roadmap_id,
            LearningRoadmap.user_id == student.id,
        )
        .first()
    )
    if roadmap is None:
        return error_response(404, "roadmap_not_found", "Learning roadmap not found.")
    activities = (
        db.query(LearningActivity)
        .filter(
            LearningActivity.roadmap_id == roadmap.id,
            LearningActivity.user_id == student.id,
        )
        .order_by(LearningActivity.completed_at.desc())
        .all()
    )
    completed = [activity for activity in activities if activity.status == "completed"]
    remaining = [activity for activity in activities if activity.status != "completed"]

    gap_count = 0
    shared_skills = []
    if gap_report_id:
        report = (
            db.query(LearningGapReport)
            .filter(
                LearningGapReport.id == gap_report_id,
                LearningGapReport.user_id == student.id,
            )
            .first()
        )
        if report:
            try:
                from learning_intelligence.schemas import SkillGapReportData

                data = SkillGapReportData.model_validate_json(report.report_json)
                gap_count = (
                    len(data.missing_required)
                    + len(data.missing_preferred)
                    + len(data.needs_verification)
                    + len(data.partially_demonstrated)
                )
                shared_skills = sorted({
                    item.normalized_name
                    for item in data.priorities
                    if len(item.target_requirements) > 1
                })
            except Exception:
                gap_count = len(remaining)
        else:
            return error_response(404, "gap_report_not_found", "Skill-gap report not found.")
    else:
        gap_count = len(remaining)

    next_actions = []
    for activity in remaining[:3]:
        next_actions.append(
            f"Work on {activity.skill_name}: {activity.learning_objective}"
        )

    demonstrated = sorted({
        item.normalized_name
        for item in build_student_skill_profile(
            db,
            student.id,
            _owned_resume(db, student.id, roadmap.resume_id),
        )
        if item.verification_status in {"verified", "student_entered"}
    })

    return LearningInsightsResponse(
        completed_activities=len(completed),
        in_progress_activities=sum(
            activity.status == "in_progress" for activity in activities
        ),
        remaining_gap_count=gap_count,
        demonstrated_skills=demonstrated,
        shared_target_skills=shared_skills,
        recently_completed_activity_names=[
            activity.skill_name for activity in completed[:5]
        ],
        recommended_next_actions=next_actions,
        caveat="These insights distinguish recorded learning progress from deterministic job-match results and do not calculate a career-readiness score.",
    )
