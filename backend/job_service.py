from sqlalchemy import or_
from sqlalchemy.orm import Session

from models import Job


def search_job_records(
    db: Session,
    *,
    query_text: str = "",
    location: str | None = None,
    limit: int | None = None,
) -> list[Job]:
    query = db.query(Job)
    if query_text.strip():
        pattern = f"%{query_text.strip()}%"
        query = query.filter(
            or_(
                Job.title.ilike(pattern),
                Job.description.ilike(pattern),
                Job.company.ilike(pattern),
                Job.location.ilike(pattern),
            )
        )
    if location and location.strip():
        query = query.filter(Job.location.ilike(f"%{location.strip()}%"))
    query = query.order_by(Job.created_at.desc())
    if limit is not None:
        query = query.limit(limit)
    return query.all()
