import re

from sqlalchemy.orm import Session

from models import StudentCareerMemory, StudentMemorySetting, User


SENSITIVE_PATTERNS = (
    re.compile(r"\b[\w.-]+@[\w.-]+\.[A-Za-z]{2,}\b"),
    re.compile(r"\b(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}\b"),
    re.compile(r"\b(?:password|api[_ -]?key|secret|token)\b", re.I),
    re.compile(r"\b(?:resume|conversation)\b.{0,20}\b(?:full|complete|entire)\b", re.I),
)


def normalize_memory_content(content: str) -> str:
    return " ".join(content.casefold().split())


def contains_sensitive_data(content: str) -> bool:
    return any(pattern.search(content) for pattern in SENSITIVE_PATTERNS)


def ensure_memory_setting(db: Session, user_id: int) -> StudentMemorySetting:
    setting = (
        db.query(StudentMemorySetting)
        .filter(StudentMemorySetting.user_id == user_id)
        .first()
    )
    if setting is None:
        setting = StudentMemorySetting(user_id=user_id, memory_enabled=1)
        db.add(setting)
        db.commit()
        db.refresh(setting)
    return setting


def memory_enabled(db: Session, user_id: int) -> bool:
    return ensure_memory_setting(db, user_id).memory_enabled == 1


def retrieve_relevant_memories(
    db: Session,
    user_id: int,
    message: str,
    limit: int = 8,
) -> list[StudentCareerMemory]:
    setting = ensure_memory_setting(db, user_id)
    if setting.memory_enabled != 1:
        return []

    text = message.casefold()
    category_terms = {
        "career_goals": ("goal", "career", "become", "aspire"),
        "target_job_roles": ("job", "role", "position", "engineer", "developer"),
        "preferred_industries": ("industry", "sector", "domain"),
        "existing_skills": ("skill", "resume", "experience"),
        "learning_preferences": ("learn", "roadmap", "study", "course", "practice"),
        "learning_progress": ("progress", "completed", "learning", "roadmap"),
        "career_interests": ("interest", "curious", "want"),
        "project_interests": ("project", "portfolio", "build"),
        "professional_preferences": ("remote", "onsite", "hybrid", "work preference"),
        "career_milestones": ("milestone", "achieved", "completed", "goal"),
    }
    relevant_categories = [
        category
        for category, terms in category_terms.items()
        if any(term in text for term in terms)
    ]

    query = (
        db.query(StudentCareerMemory)
        .filter(
            StudentCareerMemory.user_id == user_id,
            StudentCareerMemory.status == "approved",
        )
    )
    if relevant_categories:
        query = query.filter(StudentCareerMemory.category.in_(relevant_categories))
    return (
        query.order_by(
            StudentCareerMemory.updated_at.desc(),
            StudentCareerMemory.id.desc(),
        )
        .limit(limit)
        .all()
    )
