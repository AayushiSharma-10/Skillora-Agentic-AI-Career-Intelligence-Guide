import json
from sqlalchemy.orm import Session

from learning_intelligence.normalization import normalize_skill_name, skill_category
from learning_intelligence.schemas import StudentSkillEvidenceItem
from models import (
    Job,
    MatchResult,
    Resume,
    ResumeIntelligenceReport,
    StudentSkillEvidence,
)
from resume_intelligence.schemas import ResumeIntelligenceData


def _json_list(value: str | None) -> list[str]:
    try:
        parsed = json.loads(value or "[]")
    except json.JSONDecodeError:
        return []
    return [item for item in parsed if isinstance(item, str)] if isinstance(parsed, list) else []


def _merge_skill(
    merged: dict[str, StudentSkillEvidenceItem],
    *,
    skill_name: str,
    source: str,
    description: str,
    confidence: str,
    status: str,
    proficiency: str = "Unknown",
) -> None:
    normalized = normalize_skill_name(skill_name)
    if not normalized:
        return
    display = skill_name.strip()[:120] or normalized
    item = StudentSkillEvidenceItem(
        skill_name=display,
        normalized_name=normalized,
        category=skill_category(normalized),
        proficiency=proficiency,
        evidence_source=source,
        evidence_description=description[:1200],
        confidence=confidence,
        verification_status=status,
    )
    existing = merged.get(normalized)
    if existing is None:
        merged[normalized] = item
        return
    source_rank = {
        "student_entered": 6,
        "resume_extracted": 5,
        "saved_match": 4,
        "resume_inferred": 2,
        "job_intelligence": 1,
    }
    if source_rank.get(source, 0) > source_rank.get(existing.evidence_source, 0):
        merged[normalized] = item


def build_student_skill_profile(
    db: Session,
    student_id: int,
    resume: Resume | None = None,
) -> list[StudentSkillEvidenceItem]:
    merged: dict[str, StudentSkillEvidenceItem] = {}

    for evidence in (
        db.query(StudentSkillEvidence)
        .filter(StudentSkillEvidence.user_id == student_id)
        .order_by(StudentSkillEvidence.updated_at.desc())
        .all()
    ):
        _merge_skill(
            merged,
            skill_name=evidence.skill_name,
            source="student_entered",
            description=evidence.evidence_description,
            confidence=evidence.confidence,
            status=evidence.verification_status,
            proficiency=evidence.proficiency,
        )

    resumes = (
        [resume]
        if resume is not None
        else db.query(Resume).filter(Resume.user_id == student_id).order_by(Resume.resume_number.asc()).all()
    )
    for owned_resume in resumes:
        for skill in _json_list(owned_resume.skills):
            _merge_skill(
                merged,
                skill_name=skill,
                source="resume_extracted",
                description=f"Extracted deterministic skill tag from resume {owned_resume.resume_number}.",
                confidence="high",
                status="verified",
            )

        report = (
            db.query(ResumeIntelligenceReport)
            .filter(
                ResumeIntelligenceReport.user_id == student_id,
                ResumeIntelligenceReport.resume_id == owned_resume.id,
            )
            .order_by(ResumeIntelligenceReport.created_at.desc())
            .first()
        )
        if report is not None:
            try:
                data = ResumeIntelligenceData.model_validate_json(report.report_json)
            except Exception:
                data = None
            if data is not None:
                for grounded in data.profile.technical_skills:
                    _merge_skill(
                        merged,
                        skill_name=grounded.value,
                        source="resume_extracted"
                        if grounded.classification == "extracted"
                        else "resume_inferred",
                        description=" ".join(grounded.evidence),
                        confidence=grounded.confidence,
                        status="verified"
                        if grounded.classification == "extracted"
                        else "inferred",
                    )
                for grounded in data.profile.projects:
                    for project_skill in grounded.demonstrated_skills:
                        _merge_skill(
                            merged,
                            skill_name=project_skill.value,
                            source="resume_extracted"
                            if project_skill.classification == "extracted"
                            else "resume_inferred",
                            description=" ".join(project_skill.evidence),
                            confidence=project_skill.confidence,
                            status="verified"
                            if project_skill.classification == "extracted"
                            else "inferred",
                        )

        matches = (
            db.query(MatchResult)
            .filter(
                MatchResult.user_id == student_id,
                MatchResult.resume_id == owned_resume.id,
            )
            .all()
        )
        for match in matches:
            for skill in _json_list(match.matched_skills):
                _merge_skill(
                    merged,
                    skill_name=skill,
                    source="saved_match",
                    description=f"Listed as matched by a saved deterministic match (match {match.id}).",
                    confidence="medium",
                    status="verified",
                )

    return sorted(
        merged.values(),
        key=lambda item: (item.category, item.normalized_name),
    )
