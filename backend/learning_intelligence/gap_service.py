import json
from collections import Counter

from sqlalchemy.orm import Session

from learning_intelligence.normalization import normalize_skill_name, skill_category
from learning_intelligence.schemas import (
    GapTarget,
    SkillGapItem,
    SkillGapReportData,
)
from models import Job, JobIntelligenceAnalysis, MatchResult, Resume
from job_intelligence.schemas import JobAnalysisDraft


def _json_list(value: str | None) -> list[str]:
    try:
        parsed = json.loads(value or "[]")
    except json.JSONDecodeError:
        return []
    return [item for item in parsed if isinstance(item, str)] if isinstance(parsed, list) else []


def _job_requirements(db: Session, job: Job) -> list[tuple[str, str, str]]:
    record = (
        db.query(JobIntelligenceAnalysis)
        .filter(JobIntelligenceAnalysis.job_id == job.id)
        .order_by(JobIntelligenceAnalysis.created_at.desc())
        .first()
    )
    if record is not None:
        try:
            analysis = JobAnalysisDraft.model_validate_json(record.analysis_json)
            result = []
            for requirement in analysis.requirements:
                if requirement.evidence:
                    result.append(
                        (
                            requirement.claim,
                            requirement.importance,
                            "preferred"
                            if requirement.importance == "preferred"
                            else "required",
                        )
                    )
            if result:
                return result
        except Exception:
            pass

    result = []
    for skill in _json_list(job.required_skills):
        result.append((skill, "unspecified", "required"))
    return result


def build_gap_report(
    db: Session,
    *,
    student_id: int,
    resume: Resume | None,
    profile_skills: list,
    jobs: list[Job],
    career_goal: str | None,
) -> SkillGapReportData:
    profile_by_name = {
        item.normalized_name: item
        for item in profile_skills
    }
    targets: dict[str, list[GapTarget]] = {}
    target_counter: Counter[str] = Counter()

    for job in jobs:
        for claim, importance, requirement_type in _job_requirements(db, job):
            normalized = normalize_skill_name(claim)
            if not normalized:
                continue
            target_counter[normalized] += 1
            targets.setdefault(normalized, []).append(
                GapTarget(
                    job_id=job.id,
                    job_title=job.title[:300],
                    requirement_type=requirement_type,
                    importance="high"
                    if importance == "must_have" or requirement_type == "required"
                    else "medium",
                )
            )

    already = []
    partial = []
    missing_required = []
    missing_preferred = []
    needs_verification = []

    for normalized, gap_targets in targets.items():
        skill_name = gap_targets[0].job_title
        display_name = next(
            (
                claim
                for job in jobs
                for claim, _, _ in _job_requirements(db, job)
                if normalize_skill_name(claim) == normalized
            ),
            normalized,
        )
        current = profile_by_name.get(normalized)
        has_required = any(
            target.requirement_type == "required"
            for target in gap_targets
        )
        has_preferred = any(
            target.requirement_type == "preferred"
            for target in gap_targets
        )
        importance = "high" if has_required else "medium"
        shared = target_counter[normalized] > 1

        if current is None:
            classification = "preferred_but_not_mandatory" if has_preferred and not has_required else "missing"
            evidence = []
        elif current.verification_status == "inferred":
            classification = "needs_verification"
            evidence = [current]
        elif current.proficiency == "Unknown":
            classification = "partially_demonstrated"
            evidence = [current]
        else:
            classification = "already_demonstrated"
            evidence = [current]

        if classification == "missing" or classification == "preferred_but_not_mandatory":
            priority = "high" if has_required and (shared or importance == "high") else "medium" if has_required else "low"
            priority_explanation = (
                f"High priority because this is required"
                + (f" and shared across {target_counter[normalized]} target jobs." if shared else ".")
                if priority == "high"
                else f"Medium priority because this is required but is not shared across multiple selected jobs."
                if priority == "medium"
                else "Low priority because this target is preferred or there is no selected required context."
            )
        elif classification == "needs_verification":
            priority = "medium"
            priority_explanation = "Medium priority because current evidence is inferred and should be clarified or verified."
        elif classification == "partially_demonstrated":
            priority = "medium"
            priority_explanation = "Medium priority because the skill is visible but proficiency or evidence depth is unknown."
        else:
            priority = "low"
            priority_explanation = "Low learning priority because current evidence already demonstrates this skill."

        item = SkillGapItem(
            skill_name=display_name,
            normalized_name=normalized,
            category=skill_category(normalized),
            target_requirements=gap_targets,
            current_evidence=evidence,
            classification=classification,
            importance=importance,
            priority=priority,
            explanation=(
                f"No supported evidence for {display_name} was found."
                if not evidence
                else f"{display_name} is supported by {current.evidence_source} evidence."
            ),
            recommended_learning_objective=(
                f"Demonstrate practical proficiency in {display_name}"
                if classification != "already_demonstrated"
                else f"Strengthen portfolio evidence for {display_name}"
            ),
            priority_explanation=priority_explanation,
        )

        if classification == "already_demonstrated":
            already.append(item)
        elif classification == "partially_demonstrated":
            partial.append(item)
        elif classification == "needs_verification":
            needs_verification.append(item)
        elif classification == "preferred_but_not_mandatory":
            missing_preferred.append(item)
        else:
            missing_required.append(item)

    already.sort(key=lambda item: item.normalized_name)
    partial.sort(key=lambda item: item.normalized_name)
    missing_required.sort(key=lambda item: (item.priority != "high", item.normalized_name))
    missing_preferred.sort(key=lambda item: item.normalized_name)
    needs_verification.sort(key=lambda item: item.normalized_name)
    priorities = sorted(
        [*missing_required, *partial, *needs_verification, *missing_preferred],
        key=lambda item: (
            {"high": 0, "medium": 1, "low": 2}[item.priority],
            item.normalized_name,
        ),
    )

    snapshots = {}
    if resume is not None:
        for job in jobs:
            match = (
                db.query(MatchResult)
                .filter(
                    MatchResult.user_id == student_id,
                    MatchResult.resume_id == resume.id,
                    MatchResult.job_id == job.id,
                )
                .first()
            )
            if match is not None:
                snapshots[str(job.id)] = {
                    "match_id": match.id,
                    "skill_match": match.skill_match,
                    "semantic_match": match.semantic_match,
                    "final_match": match.final_match,
                }

    return SkillGapReportData(
        resume_id=resume.id if resume else None,
        career_goal=career_goal,
        target_job_ids=[job.id for job in jobs],
        general_role_analysis=bool(career_goal and not jobs),
        deterministic_match_snapshots=snapshots,
        already_demonstrated=already,
        partially_demonstrated=partial,
        missing_required=missing_required,
        missing_preferred=missing_preferred,
        needs_verification=needs_verification,
        priorities=priorities,
        limitations=[
            "Missing evidence does not prove that a skill is absent.",
            "General career-goal analysis is not based on a specific employer.",
            "Priority levels are transparent rule-based guidance, not validated readiness scores.",
        ],
    )
