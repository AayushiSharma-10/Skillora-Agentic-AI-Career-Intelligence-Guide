PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def generate_roadmap(
    job_title: str,
    matched_skills: list[str],
    missing_skills: list[str],
    recommendations: list[dict],
    skill_match: float,
    semantic_match: float,
    final_match: float,
) -> dict:
    sorted_recs = sorted(
        recommendations,
        key=lambda item: PRIORITY_ORDER.get(item.get("priority", "medium"), 1),
    )

    high_priority = [rec for rec in sorted_recs if rec.get("priority") == "high"]
    medium_priority = [rec for rec in sorted_recs if rec.get("priority") == "medium"]
    low_priority = [rec for rec in sorted_recs if rec.get("priority") == "low"]

    phases = []

    if high_priority:
        phases.append(
            {
                "phase": 1,
                "title": "Critical skill gaps",
                "duration": "2-4 weeks",
                "focus": "Close the highest-impact missing skills first.",
                "skills": [rec["skill"] for rec in high_priority],
                "actions": [
                    rec.get("project") or f"Build a project using {rec['skill']}"
                    for rec in high_priority
                ],
            }
        )

    if medium_priority:
        phases.append(
            {
                "phase": len(phases) + 1,
                "title": "Role readiness",
                "duration": "3-5 weeks",
                "focus": "Strengthen supporting skills required by the role.",
                "skills": [rec["skill"] for rec in medium_priority],
                "actions": [
                    rec.get("project") or f"Practice {rec['skill']} with a mini project"
                    for rec in medium_priority
                ],
            }
        )

    if low_priority or (not phases and sorted_recs):
        fallback = low_priority or sorted_recs
        phases.append(
            {
                "phase": len(phases) + 1,
                "title": "Polish and differentiate",
                "duration": "2-3 weeks",
                "focus": "Add depth and portfolio proof for remaining gaps.",
                "skills": [rec["skill"] for rec in fallback],
                "actions": [
                    rec.get("project") or f"Document learning progress for {rec['skill']}"
                    for rec in fallback
                ],
            }
        )

    improvement_areas = []

    if semantic_match < skill_match - 10:
        improvement_areas.append(
            {
                "area": "Experience narrative",
                "reason": "Your resume wording does not yet reflect the job context strongly.",
                "actions": [
                    "Rewrite project bullets to mirror the job description language.",
                    "Highlight outcomes, metrics, and tools mentioned in the posting.",
                ],
            }
        )

    if semantic_match < 60:
        improvement_areas.append(
            {
                "area": "Role alignment",
                "reason": "Overall profile similarity to the job is still moderate.",
                "actions": [
                    "Add a summary section tailored to this role.",
                    "Include relevant coursework, internships, or portfolio links.",
                ],
            }
        )

    if skill_match < 50:
        improvement_areas.append(
            {
                "area": "Core technical stack",
                "reason": "Several required skills are not yet visible on your resume.",
                "actions": [
                    f"Prioritize learning: {', '.join(missing_skills[:4]) or 'foundational role skills'}.",
                    "Add completed learning projects to your resume once done.",
                ],
            }
        )
    elif matched_skills:
        improvement_areas.append(
            {
                "area": "Strength leverage",
                "reason": "You already match part of the stack—make those skills more visible.",
                "actions": [
                    f"Move matched skills to the top of your resume: {', '.join(matched_skills[:5])}.",
                    "Add one portfolio project that combines your strongest matched skills.",
                ],
            }
        )

    if final_match >= 75:
        summary = (
            f"You are a strong fit for {job_title}. Focus on polishing presentation "
            "and closing the remaining gaps."
        )
    elif final_match >= 50:
        summary = (
            f"You are moderately aligned with {job_title}. Follow the phased roadmap "
            "to improve both skills and resume positioning."
        )
    else:
        summary = (
            f"You have foundational gaps for {job_title}. Start with critical skills, "
            "then improve how your experience is presented."
        )

    return {
        "summary": summary,
        "target_role": job_title,
        "estimated_timeline_weeks": sum(
            int(phase["duration"].split("-")[0]) for phase in phases
        )
        if phases
        else 0,
        "phases": phases,
        "improvement_areas": improvement_areas,
        "next_steps": [
            f"Learn {rec['skill']}: {rec.get('reason', 'Required for this role')}"
            for rec in sorted_recs[:5]
        ],
    }
