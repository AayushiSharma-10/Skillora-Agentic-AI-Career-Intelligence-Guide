import json
import logging
from typing import TypeVar

from pydantic import BaseModel
from sqlalchemy.orm import joinedload
from sqlalchemy.exc import SQLAlchemyError
from pydantic import ValidationError

from ai.providers.base import ProviderResult
from ai.services.career_ai_service import CareerAIService
from ai.services.job_ai_service import JobAIService
from ai.services.resume_ai_service import ResumeAIService
from ai.services.ai_service import redact_resume_contact_details
from agent.schemas import (
    JobMatchesArguments,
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
from models import Job, MatchResult, Resume, ResumeIntelligenceReport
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
    return ToolExecutionResult(
        data={
            "profile": data.profile.model_dump(mode="json"),
            "known_skills": data.known_skills,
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


def create_career_tool_registry() -> ToolRegistry:
    return ToolRegistry(
        [
            ToolSpec(
                name="get_student_resume",
                description="Retrieve one of the authenticated student's own resume skills and a short redacted excerpt.",
                arguments_model=ResumeIdArguments,
                handler=_get_student_resume,
            ),
            ToolSpec(
                name="analyze_student_resume",
                description="Run the existing structured resume analysis on an owned resume after user consent.",
                arguments_model=ResumeIdArguments,
                handler=_analyze_student_resume,
            ),
            ToolSpec(
                name="search_jobs",
                description="Search available jobs by title, company, description, or location.",
                arguments_model=SearchJobsArguments,
                handler=_search_jobs,
            ),
            ToolSpec(
                name="get_job_matches",
                description="Retrieve this student's saved ranked matches for one of their resumes.",
                arguments_model=JobMatchesArguments,
                handler=_get_job_matches,
            ),
            ToolSpec(
                name="analyze_skill_gaps",
                description="Compare an owned resume's skills with one job's required skills using the existing deterministic matcher.",
                arguments_model=ResumeJobArguments,
                handler=_analyze_skill_gaps,
            ),
            ToolSpec(
                name="prioritize_skill_gaps",
                description="Create rule-based learning priorities for the missing skills in an owned resume and selected job.",
                arguments_model=ResumeJobArguments,
                handler=_prioritize_skill_gaps,
            ),
            ToolSpec(
                name="explain_job_match",
                description="Explain an existing saved match for the authenticated student using the existing AI explanation service.",
                arguments_model=ResumeJobArguments,
                handler=_explain_job_match,
            ),
            ToolSpec(
                name="generate_career_insights",
                description="Generate structured career insights for one of the authenticated student's own resumes.",
                arguments_model=ResumeIdArguments,
                handler=_generate_career_insights,
            ),
            ToolSpec(
                name="get_detailed_resume_profile",
                description="Retrieve an evidence-backed structured profile from one of the student's own resumes.",
                arguments_model=ResumeIdArguments,
                handler=_get_detailed_resume_profile,
            ),
            ToolSpec(
                name="evaluate_resume_quality",
                description="Retrieve the transparent content-quality evaluation for one of the student's own resumes.",
                arguments_model=ResumeIdArguments,
                handler=_evaluate_resume_quality,
            ),
            ToolSpec(
                name="identify_resume_strengths_and_weaknesses",
                description="Retrieve evidence-backed strengths and development areas from an owned resume.",
                arguments_model=ResumeIdArguments,
                handler=_identify_resume_strengths_and_weaknesses,
            ),
            ToolSpec(
                name="generate_resume_improvements",
                description="Retrieve reviewable improvement suggestions for an owned resume without changing its file.",
                arguments_model=ResumeIdArguments,
                handler=_generate_resume_improvements,
            ),
            ToolSpec(
                name="assess_resume_career_suitability",
                description="Assess fit against existing saved deterministic job matches for an owned resume.",
                arguments_model=ResumeIdArguments,
                handler=_assess_resume_career_suitability,
            ),
        ]
    )
