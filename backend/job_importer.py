import json
import os
from pathlib import Path

import pandas as pd
from sqlalchemy.orm import Session

from models import Job
from skill_extractor import extract_skills

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATASET_PATH = PROJECT_ROOT / "data" / "job_descriptions.csv"
IMPORT_LIMIT = int(os.getenv("JOB_IMPORT_LIMIT", "1000"))
IMPORT_SCAN_ROWS = int(os.getenv("JOB_IMPORT_SCAN_ROWS", "50000"))


def _build_description(row) -> str:
    parts = [
        str(row.get("Job Title", "") or ""),
        str(row.get("Role", "") or ""),
        str(row.get("Job Description", "") or ""),
        str(row.get("Responsibilities", "") or ""),
        str(row.get("Qualifications", "") or ""),
        str(row.get("skills", "") or ""),
    ]
    return "\n".join(part for part in parts if part and part != "nan")


def import_jobs_from_dataset(db: Session, force: bool = False) -> dict:
    if not DATASET_PATH.exists():
        return {"imported": 0, "message": "Dataset file not found"}

    existing = db.query(Job).filter(Job.source_id.isnot(None)).count()
    if existing >= 100 and not force:
        return {"imported": 0, "total": existing, "message": "Dataset jobs already imported"}

    df = pd.read_csv(DATASET_PATH, nrows=IMPORT_SCAN_ROWS, low_memory=False)
    if df.empty:
        return {"imported": 0, "message": "Dataset is empty"}

    step = max(len(df) // IMPORT_LIMIT, 1)
    imported = 0
    seen_titles: set[str] = set()

    for index in range(0, len(df), step):
        if imported >= IMPORT_LIMIT:
            break

        row = df.iloc[index]
        title = str(row.get("Job Title", "")).strip()
        if not title or title.lower() == "nan":
            continue

        title_key = title.lower()
        if title_key in seen_titles:
            continue
        seen_titles.add(title_key)

        source_id = str(row.get("Job Id", "")).strip()
        if source_id and db.query(Job).filter(Job.source_id == source_id).first():
            continue

        description = _build_description(row)
        if len(description) < 80:
            continue

        dataset_skills = []
        raw_skills = row.get("skills")
        if isinstance(raw_skills, str):
            dataset_skills = [
                skill.strip().lower()
                for skill in raw_skills.split(",")
                if skill.strip()
            ][:20]

        extracted = extract_skills(description)
        merged_skills = sorted(set(extracted + dataset_skills))[:25]

        job = Job(
            source_id=source_id or None,
            title=title[:255],
            description=description,
            required_skills=json.dumps(merged_skills),
            company=str(row.get("Company", "") or "")[:255] or None,
            location=str(row.get("location", "") or "")[:255] or None,
            work_type=str(row.get("Work Type", "") or "")[:100] or None,
            salary_range=str(row.get("Salary Range", "") or "")[:100] or None,
        )
        db.add(job)
        imported += 1

        if imported % 100 == 0:
            db.commit()

    db.commit()
    total = db.query(Job).count()
    return {"imported": imported, "total": total, "message": "Dataset import complete"}


def ensure_jobs_imported(db: Session) -> dict:
    return import_jobs_from_dataset(db)
