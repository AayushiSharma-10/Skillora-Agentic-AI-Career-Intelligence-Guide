import json
import math

from sqlalchemy.orm import Session, joinedload

from models import MatchResult
from resume_intelligence.service import SavedJobMatch


class ResumeIntelligenceDataError(ValueError):
    pass


def load_string_list(value: str | None, field_name: str) -> list[str]:
    try:
        parsed = json.loads(value or "[]")
    except json.JSONDecodeError as exc:
        raise ResumeIntelligenceDataError(
            f"Stored {field_name} data is invalid"
        ) from exc
    if not isinstance(parsed, list) or not all(isinstance(item, str) for item in parsed):
        raise ResumeIntelligenceDataError(f"Stored {field_name} data is invalid")
    return parsed


def load_saved_matches(
    db: Session,
    user_id: int,
    resume_id: int,
) -> list[SavedJobMatch]:
    matches = (
        db.query(MatchResult)
        .options(joinedload(MatchResult.job))
        .filter(
            MatchResult.user_id == user_id,
            MatchResult.resume_id == resume_id,
        )
        .order_by(MatchResult.final_match.desc(), MatchResult.updated_at.desc())
        .limit(10)
        .all()
    )
    result = []
    for match in matches:
        if match.job is None:
            continue
        if not math.isfinite(match.final_match) or not 0 <= match.final_match <= 100:
            raise ResumeIntelligenceDataError("Stored match score is invalid")
        result.append(
            SavedJobMatch(
                job_id=match.job_id,
                job_title=match.job.title,
                final_match=match.final_match,
                matched_skills=load_string_list(match.matched_skills, "matched skills"),
                missing_skills=load_string_list(match.missing_skills, "missing skills"),
            )
        )
    return result
