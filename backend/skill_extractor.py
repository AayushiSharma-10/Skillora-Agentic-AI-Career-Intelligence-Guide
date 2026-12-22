import json
import os
import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
VOCAB_PATH = PROJECT_ROOT / "ml" / "skills_vocabulary.json"

SKILL_ALIASES = {
    "python": ["python", "python3"],
    "java": ["java"],
    "c++": ["c++", "cpp"],
    "javascript": ["javascript", "js"],
    "typescript": ["typescript", "ts"],
    "react": ["react", "react.js", "reactjs"],
    "angular": ["angular", "angular.js"],
    "vue": ["vue", "vue.js", "vuejs"],
    "node.js": ["node.js", "nodejs", "node"],
    "express": ["express", "express.js"],
    "fastapi": ["fastapi"],
    "django": ["django"],
    "flask": ["flask"],
    "sql": ["sql"],
    "postgresql": ["postgresql", "postgres", "psql"],
    "mysql": ["mysql"],
    "mongodb": ["mongodb", "mongo"],
    "redis": ["redis"],
    "docker": ["docker"],
    "kubernetes": ["kubernetes", "k8s"],
    "aws": ["aws", "amazon web services"],
    "azure": ["azure", "microsoft azure"],
    "gcp": ["gcp", "google cloud", "google cloud platform"],
    "git": ["git"],
    "github": ["github"],
    "machine learning": ["machine learning", "ml"],
    "deep learning": ["deep learning", "dl"],
    "artificial intelligence": ["artificial intelligence", "ai"],
    "natural language processing": ["natural language processing", "nlp"],
    "tensorflow": ["tensorflow"],
    "pytorch": ["pytorch"],
    "scikit-learn": ["scikit-learn", "sklearn", "scikit learn"],
    "pandas": ["pandas"],
    "numpy": ["numpy"],
    "data analysis": ["data analysis", "data analytics"],
    "data science": ["data science"],
    "rest api": ["rest api", "restful api", "rest services"],
    "graphql": ["graphql"],
    "html": ["html"],
    "css": ["css"],
}


def _load_trained_aliases() -> dict[str, list[str]]:
    if not VOCAB_PATH.exists():
        return {}

    try:
        payload = json.loads(VOCAB_PATH.read_text(encoding="utf-8"))
        trained = payload.get("aliases", {})
        merged = {}
        for skill, aliases in trained.items():
            canonical = skill.lower().strip()
            alias_list = [canonical]
            for alias in aliases:
                cleaned = alias.lower().strip()
                if cleaned:
                    alias_list.append(cleaned)
            merged[canonical] = sorted(set(alias_list))
        return merged
    except (OSError, json.JSONDecodeError):
        return {}


def get_skill_aliases() -> dict[str, list[str]]:
    merged = dict(SKILL_ALIASES)
    for skill, aliases in _load_trained_aliases().items():
        if skill in merged:
            merged[skill] = sorted(set(merged[skill] + aliases))
        else:
            merged[skill] = aliases
    return merged


def extract_skills(text: str) -> list[str]:
    text_lower = text.lower()
    found_skills = []

    for canonical_skill, aliases in get_skill_aliases().items():
        for alias in aliases:
            if len(alias) <= 3:
                if re.search(rf"\b{re.escape(alias)}\b", text_lower):
                    found_skills.append(canonical_skill)
                    break
            elif alias in text_lower:
                found_skills.append(canonical_skill)
                break

    return sorted(set(found_skills))
