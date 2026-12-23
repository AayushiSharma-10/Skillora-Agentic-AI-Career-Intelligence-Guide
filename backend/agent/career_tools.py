import json
import logging
from datetime import datetime, timezone
from typing import TypeVar

from pydantic import BaseModel
from sqlalchemy.orm import joinedload

from pydantic import ValidationError

from ai.providers.base import ProviderResult
from ai.services.career_ai_service import CareerAIService
from ai.services.job_ai_service import JobAIService
from ai.services.resume_ai_service import ResumeAIService
from ai.services.ai_service import redact_resume_contact_details
from agent.schemas import (
    CompareJobsArguments,
    EmptyToolArguments,
    CareerGoalToolCreateArguments,
    CareerGoalToolIdArguments,
    CareerGoalToolUpdateArguments,
    JobIdArguments,
    JobIntelligenceArguments,
    JobMatchesArguments,
    LearningProgressArguments,
    LearningRoadmapToolArguments,
    SkillGapArguments,
    SkillProfileArguments,
    SkillRecommendationsArguments,
    UpdateLearningProgressArguments,
    ResumeIdArguments,
    ResumeJobArguments,
    SearchJobsArguments,
)
from agent.tool_registry import (
    ToolExecutionContext,
    ToolExecutionError,
    ToolExecutionResult,
    ToolRegistry,
    ToolSpec,
)
from job_service import search_job_records
from job_intelligence.repository import (
    JobIntelligenceDataError,
    load_current_analysis,
    job_source_fingerprint,
    save_job_analysis,
)
from job_intelligence.schemas import JobAnalysisDraft
from job_intelligence.service import ANALYSIS_VERSION, JobIntelligenceService
from career_intelligence.service import CareerIntelligenceService
from learning_intelligence.gap_service import build_gap_report
from learning_intelligence.profile_service import build_student_skill_profile
from learning_intelligence.normalization import normalize_skill_name, skill_category
from learning_intelligence.service import LearningRoadmapService
from models import (
    CareerGoal,
    Job,
    JobIntelligenceAnalysis,
    LearningActivity,
    LearningGapReport,
    LearningRoadmap,
    MatchResult,
    Resume,
    ResumeIntelligenceReport,
    StudentSkillEvidence,
)
from recommendation_engine import generate_recommendations
from resume_intelligence.repository import (
    ResumeIntelligenceDataError,
    load_saved_matches,
)
from resume_intelligence.schemas import ResumeIntelligenceData
from resume_intelligence.service import (
    ANALYSIS_VERSION,
    ResumeIntelligenceService,
)
from skill_extractor import extract_skills
from skill_matcher import calculate_skill_match

ArgumentsModel = TypeVar("ArgumentsModel", bound=BaseModel)
RESUME_EXCERPT_LIMIT = 1600
JOB_DESCRIPTION_LIMIT = 320
logger = logging.getLogger(__name__)


def _arguments(
    arguments: BaseModel,
    expected_type: type[ArgumentsModel],
) -> ArgumentsModel:
    if not isinstance(arguments, expected_type):
        raise RuntimeError("Tool registry passed an unexpected arguments model")
    return arguments


def _json_string_list(value: str | None, field_name: str) -> list[str]:
    try:
        parsed = json.loads(value or "[]")
    except json.JSONDecodeError as exc:
        raise ToolExecutionError(
            "stored_data_invalid",
            f"The stored {field_name} data is invalid.",
        ) from exc
    if not isinstance(parsed, list) or not all(
        isinstance(item, str) for item in parsed
    ):
        raise ToolExecutionError(
            "stored_data_invalid",
            f"The stored {field_name} data is invalid.",
        )
    return parsed


def _resume(context: ToolExecutionContext, resume_id: int) -> Resume:
    if (
        context.selected_resume_id is not None
        and context.selected_resume_id != resume_id
    ):
        raise ToolExecutionError(
            "resume_context_mismatch",
            "Use the resume selected for this conversation.",
        )
    resume = (
        context.db.query(Resume)
        .filter(Resume.id == resume_id, Resume.user_id == context.student.id)
        .first()
    )
    if resume is None:
        raise ToolExecutionError("resume_not_found", "Resume not found.")
    return resume


def _job(context: ToolExecutionContext, job_id: int) -> Job:
    if context.selected_job_id is not None and context.selected_job_id != job_id:
        raise ToolExecutionError(
            "job_context_mismatch",
            "Use the job selected for this conversation.",
        )
    job = context.db.query(Job).filter(Job.id == job_id).first()
    if job is None:
        raise ToolExecutionError("job_not_found", "Job not found.")
    return job


def _required_skills(job: Job) -> list[str]:
    skills = _json_string_list(job.required_skills, "job skills")
    return skills or extract_skills(job.description or "")


def _resume_and_job(
    context: ToolExecutionContext,
    arguments: ResumeJobArguments,
) -> tuple[Resume, Job]:
    return _resume(context, arguments.resume_id), _job(context, arguments.job_id)


async def _get_student_resume(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    arguments = _arguments(raw_arguments, ResumeIdArguments)
    resume = _resume(context, arguments.resume_id)
    text = redact_resume_contact_details((resume.extracted_text or "").strip())
    excerpt = text[:RESUME_EXCERPT_LIMIT]
    return ToolExecutionResult(
        data={
            "resume_id": resume.id,
            "resume_number": resume.resume_number,
            "skills": _json_string_list(resume.skills, "resume skills"),
            "resume_excerpt": excerpt,
            "excerpt_truncated": len(text) > len(excerpt),
        },
        summary="Retrieved the selected resume's extracted skills and a redacted excerpt.",
    )


async def _analyze_student_resume(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    arguments = _arguments(raw_arguments, ResumeIdArguments)
    resume = _resume(context, arguments.resume_id)
    resume_text = (resume.extracted_text or "").strip()
    if not resume_text:
        raise ToolExecutionError(
            "resume_text_unavailable",
            "This resume has no extractable text to analyze.",
        )
    analysis, provider_result = await ResumeAIService(context.ai_service).analyze(
        resume_text=resume_text,
        known_skills=_json_string_list(resume.skills, "resume skills"),
    )
    return ToolExecutionResult(
        data=analysis.model_dump(mode="json"),
        summary="Analyzed the selected resume.",
        provider_result=provider_result,
    )


async def _search_jobs(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    arguments = _arguments(raw_arguments, SearchJobsArguments)
    jobs = search_job_records(
        context.db,
        query_text=arguments.query,
        location=arguments.location,
        limit=arguments.limit,
    )
    results = []
    for job in jobs:
        required_skills = _required_skills(job)
        results.append(
            {
                "job_id": job.id,
                "title": job.title,
                "company": job.company,
                "location": job.location,
                "work_type": job.work_type,
                "salary_range": job.salary_range,
                "required_skills": required_skills,
                "description_excerpt": (job.description or "")[:JOB_DESCRIPTION_LIMIT],
            }
        )
    return ToolExecutionResult(
        data={"jobs": results},
        summary=f"Found {len(results)} matching job(s).",
    )


async def _get_job_matches(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    arguments = _arguments(raw_arguments, JobMatchesArguments)
    resume = _resume(context, arguments.resume_id)
    matches = (
        context.db.query(MatchResult)
        .options(joinedload(MatchResult.job))
        .filter(
            MatchResult.user_id == context.student.id,
            MatchResult.resume_id == resume.id,
        )
        .order_by(MatchResult.final_match.desc(), MatchResult.updated_at.desc())
        .limit(arguments.limit)
        .all()
    )
    results = [
        {
            "job_id": match.job_id,
            "job_title": match.job.title if match.job else "",
            "skill_match": match.skill_match,
            "semantic_match": match.semantic_match,
            "final_match": match.final_match,
            "matched_skills": _json_string_list(match.matched_skills, "matched skills"),
            "missing_skills": _json_string_list(match.missing_skills, "missing skills"),
        }
        for match in matches
    ]
    return ToolExecutionResult(
        data={"resume_id": resume.id, "matches": results},
        summary=f"Retrieved {len(results)} saved job match(es).",
    )


async def _analyze_skill_gaps(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    arguments = _arguments(raw_arguments, ResumeJobArguments)
    resume, job = _resume_and_job(context, arguments)
    candidate_skills = _json_string_list(resume.skills, "resume skills")
    required_skills = _required_skills(job)
    result = calculate_skill_match(candidate_skills, required_skills)
    return ToolExecutionResult(
        data={
            "resume_id": resume.id,
            "job_id": job.id,
            "job_title": job.title,
            **result,
        },
        summary=f"Compared resume skills with the requirements for {job.title}.",
    )


async def _prioritize_skill_gaps(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    arguments = _arguments(raw_arguments, ResumeJobArguments)
    resume, job = _resume_and_job(context, arguments)
    result = calculate_skill_match(
        _json_string_list(resume.skills, "resume skills"),
        _required_skills(job),
    )
    recommendations = generate_recommendations(result["missing_skills"])
    return ToolExecutionResult(
        data={
            "resume_id": resume.id,
            "job_id": job.id,
            "job_title": job.title,
            "priorities": recommendations,
        },
        summary=f"Created {len(recommendations)} rule-based skill priority recommendation(s).",
    )


async def _explain_job_match(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    arguments = _arguments(raw_arguments, ResumeJobArguments)
    resume, job = _resume_and_job(context, arguments)
    match = (
        context.db.query(MatchResult)
        .filter(
            MatchResult.user_id == context.student.id,
            MatchResult.resume_id == resume.id,
            MatchResult.job_id == job.id,
        )
        .first()
    )
    if match is None:
        raise ToolExecutionError(
            "saved_match_not_found",
            "Run job matching for this resume and job before requesting an explanation.",
        )
    explanation, provider_result = await JobAIService(context.ai_service).explain(
        resume_text=resume.extracted_text or "",
        job_description=job.description or "",
        matched_skills=_json_string_list(match.matched_skills, "matched skills"),
        missing_skills=_json_string_list(match.missing_skills, "missing skills"),
        scores={
            "skill_match": match.skill_match,
            "semantic_match": match.semantic_match,
            "final_match": match.final_match,
        },
    )
    return ToolExecutionResult(
        data={
            "job_id": job.id,
            "job_title": job.title,
            "scores": {
                "skill_match": match.skill_match,
                "semantic_match": match.semantic_match,
                "final_match": match.final_match,
            },
            "matched_skills": _json_string_list(match.matched_skills, "matched skills"),
            "missing_skills": _json_string_list(match.missing_skills, "missing skills"),
            "explanation": explanation.model_dump(mode="json"),
        },
        summary=f"Generated an explanation for the saved match with {job.title}.",
        provider_result=provider_result,
    )


async def _generate_career_insights(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    arguments = _arguments(raw_arguments, ResumeIdArguments)
    resume = _resume(context, arguments.resume_id)
    resume_text = (resume.extracted_text or "").strip()
    if not resume_text:
        raise ToolExecutionError(
            "resume_text_unavailable",
            "This resume has no extractable text for career insights.",
        )
    matches = (
        context.db.query(MatchResult)
        .options(joinedload(MatchResult.job))
        .filter(
            MatchResult.user_id == context.student.id,
            MatchResult.resume_id == resume.id,
        )
        .order_by(MatchResult.final_match.desc())
        .limit(5)
        .all()
    )
    saved_matches = [
        {
            "job_title": match.job.title if match.job else "",
            "final_match": match.final_match,
            "matched_skills": _json_string_list(match.matched_skills, "matched skills"),
            "missing_skills": _json_string_list(match.missing_skills, "missing skills"),
        }
        for match in matches
    ]
    insights, provider_result = await CareerAIService(
        context.ai_service
    ).generate_insights(
        resume_text=resume_text,
        extracted_skills=_json_string_list(resume.skills, "resume skills"),
        saved_matches=saved_matches,
    )
    return ToolExecutionResult(
        data=insights.model_dump(mode="json"),
        summary="Generated personalized career insights from the selected resume.",
        provider_result=provider_result,
    )


async def _resume_intelligence(
    context: ToolExecutionContext,
    resume: Resume,
) -> tuple[ResumeIntelligenceData, ProviderResult | None]:
    report = (
        context.db.query(ResumeIntelligenceReport)
        .filter(
            ResumeIntelligenceReport.user_id == context.student.id,
            ResumeIntelligenceReport.resume_id == resume.id,
        )
        .order_by(ResumeIntelligenceReport.created_at.desc())
        .first()
    )
    if report is not None:
        try:
            return ResumeIntelligenceData.model_validate_json(report.report_json), None
        except (ValidationError, ValueError) as exc:
            raise ToolExecutionError(
                "stored_report_invalid",
                "The saved Resume Intelligence report could not be read.",
            ) from exc

    resume_text = (resume.extracted_text or "").strip()
    if not resume_text:
        raise ToolExecutionError(
            "resume_text_unavailable",
            "This resume has no extractable text to analyze.",
        )
    try:
        known_skills = _json_string_list(resume.skills, "resume skills")
        saved_matches = load_saved_matches(
            context.db,
            context.student.id,
            resume.id,
        )
    except (ToolExecutionError, ResumeIntelligenceDataError) as exc:
        raise ToolExecutionError(
            "stored_data_invalid",
            "The stored resume or match data is invalid.",
        ) from exc

    data, provider_result = await ResumeIntelligenceService(
        context.ai_service
    ).analyze(
        resume_text=resume_text,
        known_skills=known_skills,
        saved_matches=saved_matches,
    )
    report = ResumeIntelligenceReport(
        user_id=context.student.id,
        resume_id=resume.id,
        analysis_version=ANALYSIS_VERSION,
        provider=provider_result.provider,
        model=provider_result.model,
        report_json=data.model_dump_json(),
        input_tokens=provider_result.input_tokens,
        output_tokens=provider_result.output_tokens,
    )
    try:
        context.db.add(report)
        context.db.flush()
    except SQLAlchemyError as exc:
        context.db.rollback()
        logger.error(
            "Could not store a career-agent resume intelligence report for user %s, resume %s",
            context.student.id,
            resume.id,
        )
        raise ToolExecutionError(
            "report_save_failed",
            "The Resume Intelligence report could not be saved.",
        ) from exc
    return data, provider_result


async def _get_detailed_resume_profile(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    arguments = _arguments(raw_arguments, ResumeIdArguments)
    resume = _resume(context, arguments.resume_id)
    data, provider_result = await _resume_intelligence(context, resume)
    profile = data.profile
    compact_profile = {
        "professional_summary": profile.professional_summary.model_dump(mode="json")
        if profile.professional_summary
        else None,
        "technical_skills": [
            item.model_dump(mode="json") for item in profile.technical_skills[:3]
        ],
        "known_skills": data.known_skills[:10],
    }
    return ToolExecutionResult(
        data={
            "profile": compact_profile,
            "known_skills": data.known_skills[:10],
        },
        summary="Retrieved the evidence-backed profile for the selected resume.",
        provider_result=provider_result,
    )


async def _evaluate_resume_quality(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    arguments = _arguments(raw_arguments, ResumeIdArguments)
    resume = _resume(context, arguments.resume_id)
    data, provider_result = await _resume_intelligence(context, resume)
    return ToolExecutionResult(
        data={
            "quality": data.quality.model_dump(mode="json"),
            "limitations": data.limitations,
        },
        summary="Retrieved the transparent content-quality evaluation.",
        provider_result=provider_result,
    )


async def _identify_resume_strengths_and_weaknesses(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    arguments = _arguments(raw_arguments, ResumeIdArguments)
    resume = _resume(context, arguments.resume_id)
    data, provider_result = await _resume_intelligence(context, resume)
    return ToolExecutionResult(
        data={
            "strengths": [item.model_dump(mode="json") for item in data.strengths],
            "weaknesses": [item.model_dump(mode="json") for item in data.weaknesses],
        },
        summary="Retrieved evidence-backed resume strengths and development areas.",
        provider_result=provider_result,
    )


async def _generate_resume_improvements(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    arguments = _arguments(raw_arguments, ResumeIdArguments)
    resume = _resume(context, arguments.resume_id)
    data, provider_result = await _resume_intelligence(context, resume)
    return ToolExecutionResult(
        data={
            "improvements": [
                item.model_dump(mode="json") for item in data.improvements
            ]
        },
        summary="Retrieved reviewable improvement suggestions without editing the source resume.",
        provider_result=provider_result,
    )


async def _assess_resume_career_suitability(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    arguments = _arguments(raw_arguments, ResumeIdArguments)
    resume = _resume(context, arguments.resume_id)
    data, provider_result = await _resume_intelligence(context, resume)
    return ToolExecutionResult(
        data={
            "career_suitability": [
                item.model_dump(mode="json") for item in data.career_suitability
            ],
            "limitations": data.limitations,
        },
        summary="Retrieved career-fit assessments linked to saved deterministic job matches.",
        provider_result=provider_result,
    )


def _job_analysis(
    context: ToolExecutionContext,
    job: Job,
) -> tuple[JobIntelligenceAnalysis | None, JobAnalysisDraft | None]:
    try:
        return load_current_analysis(context.db, job, ANALYSIS_VERSION)
    except JobIntelligenceDataError as exc:
        raise ToolExecutionError(
            "stored_data_invalid",
            "The stored job analysis is invalid.",
        ) from exc


def _saved_match_for_job(
    context: ToolExecutionContext,
    resume: Resume,
    job: Job,
) -> MatchResult | None:
    return (
        context.db.query(MatchResult)
        .filter(
            MatchResult.user_id == context.student.id,
            MatchResult.resume_id == resume.id,
            MatchResult.job_id == job.id,
        )
        .first()
    )


def _job_intelligence_match(match: MatchResult) -> dict:
    return {
        "match_id": match.id,
        "skill_match": match.skill_match,
        "semantic_match": match.semantic_match,
        "final_match": match.final_match,
        "matched_skills": _json_string_list(match.matched_skills, "matched skills"),
        "missing_skills": _json_string_list(match.missing_skills, "missing skills"),
    }


async def _analyze_job_description(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    arguments = _arguments(raw_arguments, JobIdArguments)
    job = _job(context, arguments.job_id)
    record, analysis = _job_analysis(context, job)
    if record is not None and analysis is not None:
        return ToolExecutionResult(
            data={
                "job_id": job.id,
                "analysis": analysis.model_dump(mode="json"),
                "cached": True,
            },
            summary=f"Retrieved the current evidence-backed analysis for {job.title}.",
        )

    try:
        source_fingerprint = job_source_fingerprint(job)
        analysis, provider_result = await JobIntelligenceService(
            context.ai_service
        ).analyze(description=job.description)
        record = save_job_analysis(
            context.db,
            job,
            analysis,
            provider_result,
            ANALYSIS_VERSION,
            source_fingerprint,
        )
        _, stored_analysis = load_current_analysis(
            context.db,
            job,
            ANALYSIS_VERSION,
        )
    except JobIntelligenceDataError as exc:
        raise ToolExecutionError(
            "stored_data_invalid",
            "The job description or saved analysis could not be processed.",
        ) from exc
    except SQLAlchemyError as exc:
        context.db.rollback()
        raise ToolExecutionError(
            "analysis_save_failed",
            "The job analysis completed but could not be saved.",
        ) from exc
    if stored_analysis is None:
        raise ToolExecutionError(
            "analysis_save_failed",
            "The job analysis could not be retrieved after saving.",
        )
    return ToolExecutionResult(
        data={
            "job_id": job.id,
            "analysis": stored_analysis.model_dump(mode="json"),
            "cached": False,
        },
        summary=f"Analyzed the evidence-backed requirements for {job.title}.",
        provider_result=provider_result,
    )


async def _assess_job_suitability(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    arguments = _arguments(raw_arguments, ResumeJobArguments)
    resume, job = _resume_and_job(context, arguments)
    resume_text = redact_resume_contact_details((resume.extracted_text or "").strip())
    if not resume_text:
        raise ToolExecutionError(
            "resume_text_unavailable",
            "This resume has no extractable text to assess.",
        )
    _, analysis = _job_analysis(context, job)
    _, suitability, provider_result = await JobIntelligenceService(
        context.ai_service
    ).assess(
        description=job.description,
        resume_text=resume_text,
        analysis=analysis,
    )

    match = _saved_match_for_job(context, resume, job)
    return ToolExecutionResult(
        data={
            "job_id": job.id,
            "resume_id": resume.id,
            "suitability": suitability.model_dump(mode="json"),
            "saved_match": _job_intelligence_match(match) if match else None,
        },
        summary=f"Assessed resume evidence against {job.title}; saved match scores were not changed.",
        provider_result=provider_result,
    )


async def _compare_jobs(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    arguments = _arguments(raw_arguments, CompareJobsArguments)
    if len(set(arguments.job_ids)) != len(arguments.job_ids):
        raise ToolExecutionError("invalid_job_ids", "Each compared job must be unique.")
    if (
        context.selected_job_id is not None
        and context.selected_job_id not in arguments.job_ids
    ):
        raise ToolExecutionError(
            "job_context_mismatch",
            "Include the job selected for this conversation when comparing jobs.",
        )
    selected_resume_id = arguments.resume_id or context.selected_resume_id
    resume = (
        _resume(context, selected_resume_id)
        if selected_resume_id is not None
        else None
    )
    jobs_by_id = {
        job.id: job
        for job in context.db.query(Job).filter(Job.id.in_(arguments.job_ids)).all()
    }
    if len(jobs_by_id) != len(arguments.job_ids):
        raise ToolExecutionError("job_not_found", "One or more jobs were not found.")

    comparisons = []
    for job_id in arguments.job_ids:
        job = jobs_by_id[job_id]
        record, analysis = _job_analysis(context, job)
        match = _saved_match_for_job(context, resume, job) if resume else None
        comparisons.append(
            {
                "job_id": job.id,
                "title": job.title,
                "company": job.company,
                "location": job.location,
                "work_type": job.work_type,
                "salary_range": job.salary_range,
                "saved_match": _job_intelligence_match(match) if match else None,
                "analysis_summary": analysis.summary if record and analysis else None,
                "requirements": [
                    {
                        "claim": item.claim,
                        "category": item.category,
                        "importance": item.importance,
                    }
                    for item in analysis.requirements[:8]
                ]
                if record and analysis
                else [],
            }
        )
    return ToolExecutionResult(
        data={"resume_id": resume.id if resume else None, "jobs": comparisons},
        summary=f"Compared {len(comparisons)} existing job record(s) and their saved matches.",
    )


async def _analyze_job_intelligence(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    arguments = _arguments(raw_arguments, JobIntelligenceArguments)
    if arguments.resume_id is None:
        return await _analyze_job_description(
            context,
            JobIdArguments(job_id=arguments.job_id),
        )
    return await _assess_job_suitability(
        context,
        ResumeJobArguments(
            resume_id=arguments.resume_id,
            job_id=arguments.job_id,
        ),
    )


def _owned_resume_for_skill_tool(
    context: ToolExecutionContext,
    resume_id: int | None,
) -> Resume | None:
    if resume_id is not None:
        return _resume(context, resume_id)
    return (
        context.db.query(Resume)
        .filter(Resume.user_id == context.student.id)
        .order_by(Resume.resume_number.asc())
        .first()
    )


def _target_jobs_for_skill_tool(
    context: ToolExecutionContext,
    job_ids: list[int],
) -> list[Job]:
    if len(set(job_ids)) != len(job_ids):
        raise ToolExecutionError("invalid_job_ids", "Each target job must be unique.")
    if not job_ids:
        return []
    jobs_by_id = {
        job.id: job
        for job in context.db.query(Job).filter(Job.id.in_(job_ids)).all()
    }
    if len(jobs_by_id) != len(job_ids):
        raise ToolExecutionError("job_not_found", "One or more target jobs were not found.")
    return [jobs_by_id[job_id] for job_id in job_ids]


async def _get_student_skill_profile(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    _arguments(raw_arguments, SkillProfileArguments)
    resume = _owned_resume_for_skill_tool(
        context,
        context.selected_resume_id,
    )
    profile = build_student_skill_profile(context.db, context.student.id, resume)
    return ToolExecutionResult(
        data={
            "resume_id": resume.id if resume else None,
            "skills": [item.model_dump(mode="json") for item in profile],
        },
        summary=f"Retrieved {len(profile)} normalized student skill evidence record(s).",
    )


async def _analyze_skill_gaps_phase6(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    _arguments(raw_arguments, SkillGapArguments)
    if context.selected_job_id is None:
        raise ToolExecutionError(
            "target_required",
            "Select an existing target job for this conversation.",
        )
    resume = _owned_resume_for_skill_tool(context, context.selected_resume_id)
    jobs = _target_jobs_for_skill_tool(context, [context.selected_job_id])
    profile = build_student_skill_profile(context.db, context.student.id, resume)
    report = build_gap_report(
        context.db,
        student_id=context.student.id,
        resume=resume,
        profile_skills=profile,
        jobs=jobs,
        career_goal=None,
    )
    record = LearningGapReport(
        user_id=context.student.id,
        resume_id=resume.id if resume else None,
        target_job_ids_json=json.dumps([context.selected_job_id]),
        career_goal=None,
        report_json=report.model_dump_json(),
    )
    try:
        context.db.add(record)
        context.db.commit()
        context.db.refresh(record)
    except SQLAlchemyError as exc:
        context.db.rollback()
        raise ToolExecutionError(
            "gap_report_save_failed",
            "The skill-gap report could not be saved.",
        ) from exc
    return ToolExecutionResult(
        data={
            "report_id": record.id,
            **report.model_dump(mode="json"),
        },
        summary="Created a transparent deterministic skill-gap report.",
    )


async def _prioritize_missing_skills(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    _arguments(raw_arguments, SkillGapArguments)
    if context.selected_job_id is None:
        raise ToolExecutionError(
            "target_required",
            "Select an existing target job for this conversation.",
        )
    resume = _owned_resume_for_skill_tool(context, context.selected_resume_id)
    jobs = _target_jobs_for_skill_tool(context, [context.selected_job_id])
    profile = build_student_skill_profile(context.db, context.student.id, resume)
    report = build_gap_report(
        context.db,
        student_id=context.student.id,
        resume=resume,
        profile_skills=profile,
        jobs=jobs,
        career_goal=None,
    )
    return ToolExecutionResult(
        data={
            "priorities": [
                item.model_dump(mode="json") for item in report.priorities
            ]
        },
        summary=f"Prioritized {len(report.priorities)} skill gap(s) using transparent rules.",
    )


async def _generate_learning_roadmap(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    _arguments(raw_arguments, LearningRoadmapToolArguments)
    if context.selected_job_id is None:
        raise ToolExecutionError(
            "roadmap_target_required",
            "Select an existing target job for this conversation.",
        )

    gap_record = None
    resume = _owned_resume_for_skill_tool(context, context.selected_resume_id)
    jobs = _target_jobs_for_skill_tool(context, [context.selected_job_id])
    profile = build_student_skill_profile(context.db, context.student.id, resume)
    report = build_gap_report(
        context.db,
        student_id=context.student.id,
        resume=resume,
        profile_skills=profile,
        jobs=jobs,
        career_goal=None,
    )
    report_dict = report.model_dump(mode="json")
    job_ids = [context.selected_job_id]
    career_goal = None

    profile = build_student_skill_profile(context.db, context.student.id, resume)
    draft, provider_result = await LearningRoadmapService(
        context.ai_service
    ).generate(
        report=report_dict,
        profile=[item.model_dump(mode="json") for item in profile],
    )
    record = LearningRoadmap(
        user_id=context.student.id,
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
        context.db.add(record)
        context.db.flush()
        activity_ids = []
        for sequence, draft_activity in enumerate(draft.stages, start=1):
            activity = LearningActivity(
                roadmap_id=record.id,
                user_id=context.student.id,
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
            context.db.add(activity)
            context.db.flush()
            activity_ids.append(activity.id)
        context.db.commit()
    except SQLAlchemyError as exc:
        context.db.rollback()
        raise ToolExecutionError(
            "roadmap_save_failed",
            "The roadmap could not be saved.",
        ) from exc
    return ToolExecutionResult(
        data={
            "roadmap_id": record.id,
            "activity_ids": activity_ids,
            "learning_goal": draft.learning_goal,
            "summary": draft.summary,
            "limitations": draft.limitations,
        },
        summary=f"Created a {len(draft.stages)}-stage learning roadmap.",
        provider_result=provider_result,
    )


async def _get_learning_progress(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    arguments = _arguments(raw_arguments, LearningProgressArguments)
    roadmap = (
        context.db.query(LearningRoadmap)
        .filter(
            LearningRoadmap.id == arguments.roadmap_id,
            LearningRoadmap.user_id == context.student.id,
        )
        .first()
    )
    if roadmap is None:
        raise ToolExecutionError(
            "roadmap_not_found",
            "Learning roadmap not found.",
        )
    activities = (
        context.db.query(LearningActivity)
        .filter(
            LearningActivity.roadmap_id == roadmap.id,
            LearningActivity.user_id == context.student.id,
        )
        .order_by(LearningActivity.sequence.asc())
        .all()
    )
    completed = sum(activity.status == "completed" for activity in activities)
    return ToolExecutionResult(
        data={
            "roadmap_id": roadmap.id,
            "total_activities": len(activities),
            "completed_activities": completed,
            "completion_percentage": round(
                (completed / len(activities) * 100) if activities else 0,
                2,
            ),
            "activities": [
                {
                    "activity_id": activity.id,
                    "skill_name": activity.skill_name,
                    "status": activity.status,
                    "personal_notes": activity.personal_notes,
                    "project_evidence": activity.project_evidence,
                    "sequence": activity.sequence,
                }
                for activity in activities
            ],
        },
        summary=f"Retrieved learning progress for roadmap {roadmap.id}.",
    )


async def _update_learning_progress(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    arguments = _arguments(raw_arguments, UpdateLearningProgressArguments)
    activity = (
        context.db.query(LearningActivity)
        .filter(
            LearningActivity.id == arguments.activity_id,
            LearningActivity.user_id == context.student.id,
        )
        .first()
    )
    if activity is None:
        raise ToolExecutionError(
            "activity_not_found",
            "Learning activity not found.",
        )
    if arguments.status == "completed" and not arguments.completion_confirmed:
        raise ToolExecutionError(
            "completion_confirmation_required",
            "The student must explicitly confirm activity completion.",
        )
    if arguments.status == "completed" and not (
        arguments.project_evidence or arguments.personal_notes
    ):
        raise ToolExecutionError(
            "completion_evidence_required",
            "Add project evidence or personal notes before confirming completion.",
        )
    activity.status = arguments.status
    activity.personal_notes = arguments.personal_notes
    activity.project_evidence = arguments.project_evidence
    activity.completed_at = (
        datetime.now(timezone.utc)
        if arguments.status == "completed"
        else None
    )
    try:
        context.db.commit()
        context.db.refresh(activity)
    except SQLAlchemyError as exc:
        context.db.rollback()
        raise ToolExecutionError(
            "activity_update_failed",
            "The learning activity could not be updated.",
        ) from exc
    return ToolExecutionResult(
        data={
            "activity_id": activity.id,
            "status": activity.status,
            "completed_at": activity.completed_at.isoformat()
            if activity.completed_at
            else None,
        },
        summary=f"Updated activity {activity.id} to {activity.status}.",
    )


async def _get_skill_development_recommendations(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    _arguments(raw_arguments, SkillRecommendationsArguments)
    if context.selected_job_id is None:
        raise ToolExecutionError(
            "target_required",
            "Select an existing target job for this conversation.",
        )
    resume = _owned_resume_for_skill_tool(context, context.selected_resume_id)
    jobs = _target_jobs_for_skill_tool(context, [context.selected_job_id])
    profile = build_student_skill_profile(context.db, context.student.id, resume)
    report = build_gap_report(
        context.db,
        student_id=context.student.id,
        resume=resume,
        profile_skills=profile,
        jobs=jobs,
        career_goal=None,
    )
    next_items = report.priorities[:5]
    return ToolExecutionResult(
        data={
            "recommended_next_actions": [
                {
                    "skill_name": item.skill_name,
                    "learning_objective": item.recommended_learning_objective,
                    "priority": item.priority,
                    "explanation": item.priority_explanation,
                }
                for item in next_items
            ],
        },
        summary=f"Recommended {len(next_items)} practical next skill action(s).",
    )


async def _get_career_readiness_overview(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    _arguments(raw_arguments, EmptyToolArguments)
    service = CareerIntelligenceService(context.db, context.student.id)
    return ToolExecutionResult(
        data={
            "readiness": service.readiness().model_dump(mode="json"),
            "overview": service.overview().model_dump(mode="json"),
        },
        summary="Retrieved the unified career readiness overview.",
    )


async def _get_career_progress(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    _arguments(raw_arguments, EmptyToolArguments)
    service = CareerIntelligenceService(context.db, context.student.id)
    return ToolExecutionResult(
        data={"progress": service.progress().model_dump(mode="json")},
        summary="Retrieved actual career progress records.",
    )


async def _get_career_development_recommendations(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    _arguments(raw_arguments, EmptyToolArguments)
    service = CareerIntelligenceService(context.db, context.student.id)
    recommendations = service.recommendations()
    return ToolExecutionResult(
        data={
            "recommendations": [
                item.model_dump(mode="json") for item in recommendations
            ]
        },
        summary=f"Retrieved {len(recommendations)} evidence-based career recommendation(s).",
    )


async def _get_career_goals(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    _arguments(raw_arguments, EmptyToolArguments)
    goals = (
        context.db.query(CareerGoal)
        .filter(CareerGoal.user_id == context.student.id)
        .order_by(CareerGoal.updated_at.desc())
        .all()
    )
    return ToolExecutionResult(
        data={
            "goals": [
                {
                    "goal_id": goal.id,
                    "title": goal.title,
                    "description": goal.description,
                    "target_role": goal.target_role,
                    "target_skill": goal.target_skill,
                    "status": goal.status,
                    "completion_evidence": goal.completion_evidence,
                    "roadmap_id": goal.roadmap_id,
                }
                for goal in goals
            ]
        },
        summary=f"Retrieved {len(goals)} owned career goal(s).",
    )


async def _create_career_goal(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    arguments = _arguments(raw_arguments, CareerGoalToolCreateArguments)
    if arguments.roadmap_id is not None:
        roadmap = (
            context.db.query(LearningRoadmap)
            .filter(
                LearningRoadmap.id == arguments.roadmap_id,
                LearningRoadmap.user_id == context.student.id,
            )
            .first()
        )
        if roadmap is None:
            raise ToolExecutionError(
                "roadmap_not_found",
                "Learning roadmap not found.",
            )
    goal = CareerGoal(
        user_id=context.student.id,
        title=arguments.title,
        description=arguments.description,
        target_role=arguments.target_role,
        target_skill=arguments.target_skill,
        roadmap_id=arguments.roadmap_id,
        status="not_started",
    )
    try:
        context.db.add(goal)
        context.db.commit()
        context.db.refresh(goal)
    except SQLAlchemyError as exc:
        context.db.rollback()
        raise ToolExecutionError(
            "career_goal_save_failed",
            "The career goal could not be saved.",
        ) from exc
    return ToolExecutionResult(
        data={
            "goal_id": goal.id,
            "title": goal.title,
            "status": goal.status,
        },
        summary="Created one student-owned career goal.",
    )


async def _update_career_goal(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    arguments = _arguments(raw_arguments, CareerGoalToolUpdateArguments)
    goal = (
        context.db.query(CareerGoal)
        .filter(
            CareerGoal.id == arguments.goal_id,
            CareerGoal.user_id == context.student.id,
        )
        .first()
    )
    if goal is None:
        raise ToolExecutionError(
            "career_goal_not_found",
            "Career goal not found.",
        )
    if arguments.title is not None:
        goal.title = arguments.title
    if arguments.description is not None:
        goal.description = arguments.description
    if arguments.target_role is not None:
        goal.target_role = arguments.target_role
    if arguments.target_skill is not None:
        goal.target_skill = arguments.target_skill
    if arguments.status is not None:
        if goal.status == "completed" and arguments.status != "archived":
            raise ToolExecutionError(
                "invalid_goal_transition",
                "A completed goal can only be archived.",
            )
        goal.status = arguments.status
    try:
        context.db.commit()
        context.db.refresh(goal)
    except SQLAlchemyError as exc:
        context.db.rollback()
        raise ToolExecutionError(
            "career_goal_update_failed",
            "The career goal could not be updated.",
        ) from exc
    return ToolExecutionResult(
        data={"goal_id": goal.id, "status": goal.status},
        summary=f"Updated career goal {goal.id}.",
    )


async def _get_career_timeline(
    context: ToolExecutionContext,
    raw_arguments: BaseModel,
) -> ToolExecutionResult:
    _arguments(raw_arguments, EmptyToolArguments)
    events = CareerIntelligenceService(context.db, context.student.id).timeline(limit=20)
    return ToolExecutionResult(
        data={
            "events": [event.model_dump(mode="json") for event in events]
        },
        summary=f"Retrieved {len(events)} real career timeline event(s).",
    )


def create_career_tool_registry() -> ToolRegistry:
    return ToolRegistry(
        [
            ToolSpec(
                name="get_student_resume",
                description="Get owned resume skills.",
                arguments_model=ResumeIdArguments,
                handler=_get_student_resume,
            ),
            ToolSpec(
                name="analyze_student_resume",
                description="Analyze owned resume.",
                arguments_model=ResumeIdArguments,
                handler=_analyze_student_resume,
            ),
            ToolSpec(
                name="search_jobs",
                description="Search available jobs.",
                arguments_model=SearchJobsArguments,
                handler=_search_jobs,
            ),
            ToolSpec(
                name="get_job_matches",
                description="Get saved ranked matches.",
                arguments_model=JobMatchesArguments,
                handler=_get_job_matches,
            ),
            ToolSpec(
                name="analyze_skill_gaps",
                description="Compare resume to job.",
                arguments_model=ResumeJobArguments,
                handler=_analyze_skill_gaps,
            ),
            ToolSpec(
                name="prioritize_skill_gaps",
                description="Prioritize missing skills by rules.",
                arguments_model=ResumeJobArguments,
                handler=_prioritize_skill_gaps,
            ),
            ToolSpec(
                name="explain_job_match",
                description="Explain one saved match.",
                arguments_model=ResumeJobArguments,
                handler=_explain_job_match,
            ),
            ToolSpec(
                name="generate_career_insights",
                description="Generate career insights.",
                arguments_model=ResumeIdArguments,
                handler=_generate_career_insights,
            ),
            ToolSpec(
                name="get_detailed_resume_profile",
                description="Get resume profile.",
                arguments_model=ResumeIdArguments,
                handler=_get_detailed_resume_profile,
            ),
            ToolSpec(
                name="evaluate_resume_quality",
                description="Evaluate resume quality.",
                arguments_model=ResumeIdArguments,
                handler=_evaluate_resume_quality,
            ),
            ToolSpec(
                name="identify_resume_strengths_and_weaknesses",
                description="Get resume strengths.",
                arguments_model=ResumeIdArguments,
                handler=_identify_resume_strengths_and_weaknesses,
            ),
            ToolSpec(
                name="generate_resume_improvements",
                description="Get resume improvements.",
                arguments_model=ResumeIdArguments,
                handler=_generate_resume_improvements,
            ),
            ToolSpec(
                name="assess_resume_career_suitability",
                description="Assess saved resume-job fit.",
                arguments_model=ResumeIdArguments,
                handler=_assess_resume_career_suitability,
            ),
            ToolSpec(
                name="analyze_job_intelligence",
                description="Analyze job or resume.",
                arguments_model=JobIntelligenceArguments,
                handler=_analyze_job_intelligence,
            ),
            ToolSpec(
                name="compare_jobs",
                description="Compare jobs and matches.",
                arguments_model=CompareJobsArguments,
                handler=_compare_jobs,
            ),
            ToolSpec(
                name="analyze_student_skill_gaps",
                description="Create skill-gap report.",
                arguments_model=SkillGapArguments,
                handler=_analyze_skill_gaps_phase6,
            ),
            ToolSpec(
                name="generate_learning_roadmap",
                description="Create learning roadmap.",
                arguments_model=LearningRoadmapToolArguments,
                handler=_generate_learning_roadmap,
            ),
            ToolSpec(
                name="update_learning_progress",
                description="Update learning activity.",
                arguments_model=UpdateLearningProgressArguments,
                handler=_update_learning_progress,
            ),
            ToolSpec(
                name="get_career_readiness_overview",
                description="Get unified career readiness dimensions.",
                arguments_model=EmptyToolArguments,
                handler=_get_career_readiness_overview,
            ),
            ToolSpec(
                name="get_career_progress",
                description="Get actual career progress counts.",
                arguments_model=EmptyToolArguments,
                handler=_get_career_progress,
            ),
        ]
    )
