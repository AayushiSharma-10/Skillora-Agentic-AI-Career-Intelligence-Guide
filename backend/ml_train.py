import json
import os
import re
from collections import Counter
from pathlib import Path

import pandas as pd

from skill_extractor import SKILL_ALIASES

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATASET_PATH = PROJECT_ROOT / "data" / "job_descriptions.csv"
ML_DIR = PROJECT_ROOT / "ml"
VOCAB_PATH = ML_DIR / "skills_vocabulary.json"
META_PATH = ML_DIR / "training_meta.json"

TRAIN_SAMPLE_ROWS = int(os.getenv("TRAIN_SAMPLE_ROWS", "12000"))


def _normalize_skill(raw: str) -> str:
    skill = re.sub(r"\s+", " ", raw.strip().lower())
    skill = skill.strip(" .")
    return skill


def _parse_skills_cell(value) -> list[str]:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return []
    text = str(value)
    parts = re.split(r",|;|\||\n", text)
    skills = []
    for part in parts:
        cleaned = _normalize_skill(part)
        if cleaned and len(cleaned) <= 80:
            skills.append(cleaned)
    return skills


def _extract_known_skills(text: str) -> list[str]:
    normalized = text.lower()
    found = []
    for skill, aliases in SKILL_ALIASES.items():
        if any(re.search(rf"(?<!\w){re.escape(alias.lower())}(?!\w)", normalized) for alias in aliases):
            found.append(skill)
    return found


def train_skill_vocabulary(force: bool = False) -> dict:
    ML_DIR.mkdir(parents=True, exist_ok=True)

    if not DATASET_PATH.exists():
        return {"status": "skipped", "reason": "Dataset file not found"}

    dataset_mtime = DATASET_PATH.stat().st_mtime
    if VOCAB_PATH.exists() and not force:
        try:
            meta = json.loads(META_PATH.read_text(encoding="utf-8"))
            if meta.get("dataset_mtime") == dataset_mtime:
                return {"status": "ready", "skills": meta.get("skill_count", 0)}
        except (OSError, json.JSONDecodeError):
            pass

    df = pd.read_csv(
        DATASET_PATH,
        usecols=["skills", "Job Title", "Job Description"],
        nrows=TRAIN_SAMPLE_ROWS,
        low_memory=False,
    )

    counter: Counter[str] = Counter()
    aliases: dict[str, list[str]] = {}

    for _, row in df.iterrows():
        skills_text = " ".join(
            str(row.get(column, "") or "")
            for column in ("skills", "Job Description")
        )
        for skill in _extract_known_skills(skills_text):
            counter[skill] += 1
            aliases.setdefault(skill, [])
            if skill not in aliases[skill]:
                aliases[skill].append(skill)

    top_skills = [skill for skill, count in counter.most_common(400) if count >= 2]

    vocabulary = {
        "skills": top_skills,
        "aliases": {skill: sorted(set([skill] + aliases.get(skill, []))) for skill in top_skills},
        "frequencies": {skill: counter[skill] for skill in top_skills},
    }

    VOCAB_PATH.write_text(json.dumps(vocabulary, indent=2), encoding="utf-8")
    META_PATH.write_text(
        json.dumps(
            {
                "dataset_mtime": dataset_mtime,
                "sample_rows": TRAIN_SAMPLE_ROWS,
                "skill_count": len(top_skills),
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    return {"status": "trained", "skills": len(top_skills)}


def ensure_trained_models(force: bool = False) -> dict:
    return train_skill_vocabulary(force=force)
