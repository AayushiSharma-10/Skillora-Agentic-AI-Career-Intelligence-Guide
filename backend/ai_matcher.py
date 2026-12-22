from semantic_matcher import calculate_semantic_similarity


def calculate_final_match(
    resume_text: str,
    job_description: str,
    skill_match_percentage: float
):
    semantic_score = calculate_semantic_similarity(
        resume_text,
        job_description
    )

    final_score = (
        skill_match_percentage * 0.60
        + semantic_score * 0.40
    )

    return {
        "skill_match": round(skill_match_percentage, 2),
        "semantic_match": round(semantic_score, 2),
        "final_match": round(final_score, 2)
    }