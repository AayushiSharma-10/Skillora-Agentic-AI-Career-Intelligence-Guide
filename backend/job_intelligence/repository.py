import hashlib
import json
import logging

from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from ai.providers.base import ProviderResult
from job_intelligence.schemas import JobAnalysisDraft
from models import Job, JobIntelligenceAnalysis

logger = logging.getLogger(__name__)


class JobIntelligenceDataError(ValueError):
    pass


def job_skill_tags(job: Job) -> list[str]:
    try:
        skills = json.loads(job.required_skills or "[]")
    except json.JSONDecodeError as exc:
        raise JobIntelligenceDataError("Stored job skill tags are invalid.") from exc
    if not isinstance(skills, list) or not all(
        isinstance(skill, str) for skill in skills
    ):
        raise JobIntelligenceDataError("Stored job skill tags are invalid.")
    return skills


def job_source_fingerprint(job: Job) -> str:
    source = {
        "title": job.title,
        "description": job.description,
        "company": job.company,
        "location": job.location,
        "work_type": job.work_type,
        "salary_range": job.salary_range,
        "required_skills": job_skill_tags(job),
    }
    serialized = json.dumps(source, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def parse_job_analysis(value: str) -> JobAnalysisDraft:
    try:
        return JobAnalysisDraft.model_validate_json(value)
    except (ValidationError, ValueError) as exc:
        raise JobIntelligenceDataError("Stored job analysis is invalid.") from exc


def load_current_analysis(
    db: Session,
    job: Job,
    analysis_version: str,
) -> tuple[JobIntelligenceAnalysis | None, JobAnalysisDraft | None]:
    record = (
        db.query(JobIntelligenceAnalysis)
        .filter(
            JobIntelligenceAnalysis.job_id == job.id,
            JobIntelligenceAnalysis.source_fingerprint == job_source_fingerprint(job),
            JobIntelligenceAnalysis.analysis_version == analysis_version,
        )
        .first()
    )
    if record is None:
        return None, None
    try:
        return record, parse_job_analysis(record.analysis_json)
    except JobIntelligenceDataError:
        logger.exception("Stored job analysis is invalid for job %s", job.id)
        raise


def save_job_analysis(
    db: Session,
    job: Job,
    data: JobAnalysisDraft,
    result: ProviderResult,
    analysis_version: str,
    source_fingerprint: str,
) -> JobIntelligenceAnalysis:
    db.query(JobIntelligenceAnalysis).filter(
        JobIntelligenceAnalysis.job_id == job.id
    ).delete(synchronize_session=False)
    record = JobIntelligenceAnalysis(
        job_id=job.id,
        source_fingerprint=source_fingerprint,
        analysis_version=analysis_version,
        provider=result.provider,
        model=result.model,
        analysis_json=data.model_dump_json(),
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
    )
    db.add(record)
    try:
        db.commit()
        db.refresh(record)
        return record
    except IntegrityError:
        db.rollback()
        existing = (
            db.query(JobIntelligenceAnalysis)
            .filter(
                JobIntelligenceAnalysis.job_id == job.id,
                JobIntelligenceAnalysis.source_fingerprint
                == record.source_fingerprint,
                JobIntelligenceAnalysis.analysis_version == analysis_version,
            )
            .first()
        )
        if existing is not None:
            return existing
        logger.exception("Could not store job analysis for job %s", job.id)
        raise
    except SQLAlchemyError:
        db.rollback()
        logger.exception("Could not store job analysis for job %s", job.id)
        raise
