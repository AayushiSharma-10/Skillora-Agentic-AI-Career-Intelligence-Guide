import re

from resume_intelligence.schemas import QualityCategory, ResumeQualityAssessment

SECTION_HEADINGS = {
    "summary": re.compile(
        r"^\s*(professional\s+)?(?:summary|objective|profile)\s*$",
        re.IGNORECASE | re.MULTILINE,
    ),
    "skills": re.compile(r"^\s*(technical\s+)?skills\s*$", re.IGNORECASE | re.MULTILINE),
    "experience": re.compile(
        r"^\s*(work\s+)?experience\s*$", re.IGNORECASE | re.MULTILINE
    ),
    "education": re.compile(r"^\s*education\s*$", re.IGNORECASE | re.MULTILINE),
    "projects": re.compile(r"^\s*projects?\s*$", re.IGNORECASE | re.MULTILINE),
    "certifications": re.compile(
        r"^\s*certifications?\s*$", re.IGNORECASE | re.MULTILINE
    ),
}
METRIC_PATTERN = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:%|x|hours?|users?|projects?)?\b", re.I)


def evaluate_resume_quality(
    resume_text: str,
    known_skills: list[str],
) -> ResumeQualityAssessment:
    text = resume_text.strip()
    if not text:
        return ResumeQualityAssessment(
            overall_score=None,
            evaluated_weight=0,
            categories=[],
            not_assessed=[
                "No extractable resume text was available for content evaluation.",
                "Visual layout, typography, and PDF formatting are not assessed.",
            ],
        )

    heading_count = sum(
        bool(pattern.search(text)) for pattern in SECTION_HEADINGS.values()
    )
    headings_found = [
        name for name, pattern in SECTION_HEADINGS.items() if pattern.search(text)
    ]
    categories: list[QualityCategory] = [
        QualityCategory(
            name="section_coverage",
            weight=25,
            score=min(100, heading_count * 20),
            evaluated=True,
            explanation=(
                f"Detected {heading_count} of 6 common section headings in extracted text; "
                "this does not measure visual layout."
            ),
        )
    ]

    skills_heading = "skills" in headings_found
    if skills_heading or known_skills:
        skill_score = min(100, len(set(known_skills)) * 15 + (25 if skills_heading else 0))
        categories.append(
            QualityCategory(
                name="skills_visibility",
                weight=20,
                score=skill_score,
                evaluated=True,
                explanation=(
                    f"Based on {len(set(known_skills))} deterministic skill tags"
                    f"{' and a skills heading' if skills_heading else ''}."
                ),
            )
        )
    else:
        categories.append(
            QualityCategory(
                name="skills_visibility",
                weight=20,
                score=None,
                evaluated=False,
                explanation="Skill visibility could not be evaluated from available text.",
            )
        )

    work_or_projects = {"experience", "projects"} & set(headings_found)
    if work_or_projects:
        metrics = len(METRIC_PATTERN.findall(text))
        detail_score = min(100, 45 + (20 if len(text) >= 800 else 0) + min(metrics, 3) * 10)
        categories.append(
            QualityCategory(
                name="experience_specificity",
                weight=25,
                score=detail_score,
                evaluated=True,
                explanation=(
                    f"Based on extracted work/project sections, text length, and "
                    f"{metrics} measurable indicators; this is a content heuristic."
                ),
            )
        )
        categories.append(
            QualityCategory(
                name="achievement_evidence",
                weight=15,
                score=min(100, 40 + min(metrics, 4) * 15),
                evaluated=True,
                explanation=f"Found {metrics} numeric or measurable indicators in the text.",
            )
        )
    else:
        for name, weight in (
            ("experience_specificity", 25),
            ("achievement_evidence", 15),
        ):
            categories.append(
                QualityCategory(
                    name=name,
                    weight=weight,
                    score=None,
                    evaluated=False,
                    explanation=(
                        "No clearly labeled work or project section was found; "
                        "this category is not scored."
                    ),
                )
            )

    summary_heading = "summary" in headings_found
    if summary_heading:
        summary_text = _section_text(text, SECTION_HEADINGS["summary"])
        summary_score = min(100, 50 + min(len(summary_text) // 8, 50))
        categories.append(
            QualityCategory(
                name="career_narrative",
                weight=15,
                score=summary_score,
                evaluated=True,
                explanation=(
                    f"A summary heading was found with {len(summary_text)} extracted characters."
                ),
            )
        )
    else:
        categories.append(
            QualityCategory(
                name="career_narrative",
                weight=15,
                score=None,
                evaluated=False,
                explanation="No clearly labeled summary section was found.",
            )
        )

    evaluated = [category for category in categories if category.evaluated]
    evaluated_weight = sum(category.weight for category in evaluated)
    overall_score = None
    if evaluated_weight:
        weighted_score = sum(
            category.score * category.weight
            for category in evaluated
            if category.score is not None
        )
        overall_score = round(weighted_score / evaluated_weight)

    return ResumeQualityAssessment(
        overall_score=overall_score,
        evaluated_weight=evaluated_weight,
        categories=categories,
        not_assessed=[
            "Visual layout, typography, spacing, and PDF formatting are not assessed from extracted text."
        ],
    )


def _section_text(text: str, heading: re.Pattern[str]) -> str:
    match = heading.search(text)
    if match is None:
        return ""
    remainder = text[match.end() :]
    next_heading = re.search(
        r"^\s*(?:professional\s+)?(?:summary|skills|work\s+experience|experience|"
        r"education|projects?|certifications?)\s*$",
        remainder,
        re.IGNORECASE | re.MULTILINE,
    )
    return (remainder[: next_heading.start()] if next_heading else remainder).strip()
