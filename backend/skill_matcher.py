def calculate_skill_match(
    candidate_skills: list[str],
    required_skills: list[str]
):
    candidate_set = {
        skill.lower().strip()
        for skill in candidate_skills
    }

    required_set = {
        skill.lower().strip()
        for skill in required_skills
    }

    matched_skills = sorted(
        candidate_set.intersection(required_set)
    )

    missing_skills = sorted(
        required_set - candidate_set
    )

    if not required_set:
        match_percentage = 0
    else:
        match_percentage = (
            len(matched_skills)
            / len(required_set)
        ) * 100

    return {
        "match_percentage": round(match_percentage, 2),
        "matched_skills": matched_skills,
        "missing_skills": missing_skills
    }