import json

from ai_matcher import calculate_final_match
from recommendation_engine import generate_recommendations
from roadmap_engine import generate_roadmap
from skill_matcher import calculate_skill_match


def build_match_result(resume, job) -> dict:
    candidate_skills = json.loads(resume.skills or "[]")
    required_skills = json.loads(job.required_skills or "[]")

    skill_result = calculate_skill_match(candidate_skills, required_skills)
    ai_result = calculate_final_match(
        resume.extracted_text or "",
        job.description or "",
        skill_result["match_percentage"],
    )
    recommendations = generate_recommendations(skill_result["missing_skills"])
    roadmap = generate_roadmap(
        job.title,
        skill_result["matched_skills"],
        skill_result["missing_skills"],
        recommendations,
        ai_result["skill_match"],
        ai_result["semantic_match"],
        ai_result["final_match"],
    )

    return {
        "resume_id": resume.id,
        "resume_number": resume.resume_number,
        "job_id": job.id,
        "job_title": job.title,
        "skill_match": ai_result["skill_match"],
        "semantic_match": ai_result["semantic_match"],
        "final_match": ai_result["final_match"],
        "matched_skills": skill_result["matched_skills"],
        "missing_skills": skill_result["missing_skills"],
        "recommendations": recommendations,
        "roadmap": roadmap,
    }
