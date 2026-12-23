import json
import re
import uuid
from typing import TypedDict

from langgraph.graph import END, StateGraph
from sqlalchemy.orm import Session

from ai.services.ai_service import AIService
from models import Job, MatchResult, Resume, StudentCareerMemory, User
from learning_intelligence.profile_service import build_student_skill_profile
from learning_intelligence.gap_service import build_gap_report
from resume_intelligence.repository import load_saved_matches
from student_memory.service import memory_enabled, retrieve_relevant_memories
from career_intelligence.service import CareerIntelligenceService


SPECIALISTS = {
    "resume_intelligence",
    "job_intelligence",
    "skill_gap_learning",
    "career_intelligence",
}
MAX_STEPS = 5


class OrchestrationState(TypedDict, total=False):
    request_id: str
    student_id: int
    message: str
    resume_id: int | None
    job_id: int | None
    memory_enabled: bool
    memories: list[dict]
    intent: str
    specialists: list[str]
    specialist_results: list[dict]
    final_message: str
    memory_candidates: list[dict]
    partial_result: bool
    step_count: int
    error: str | None


def classify_intent(message: str) -> str:
    text = message.casefold()
    if any(term in text for term in ("readiness", "biggest remaining", "what should i focus", "progress toward")):
        return "career_readiness"
    if any(term in text for term in ("learning progress", "completed", "roadmap")):
        return "learning_progress"
    if any(term in text for term in ("skill gap", "missing skills", "what should i learn", "which skills")):
        return "skill_gap"
    if any(term in text for term in ("compare", "difference", "better job", "job comparison")):
        return "job_comparison"
    if any(term in text for term in ("resume", "cv", "profile", "improve my resume")):
        return "resume_review"
    if any(term in text for term in ("become", "career goal", "backend", "career", "role")):
        return "career_guidance"
    return "general"


def deterministic_specialists(intent: str) -> list[str]:
    if intent == "career_readiness":
        return ["career_intelligence"]
    if intent == "resume_review":
        return ["resume_intelligence"]
    if intent == "job_comparison":
        return ["job_intelligence"]
    if intent == "skill_gap":
        return ["skill_gap_learning"]
    if intent == "learning_progress":
        return ["skill_gap_learning"]
    if intent == "career_guidance":
        return ["resume_intelligence", "job_intelligence", "skill_gap_learning"]
    return []


def validate_specialists(specialists: list[str]) -> list[str]:
    seen = set()
    return [
        specialist
        for specialist in specialists[:MAX_STEPS]
        if specialist in SPECIALISTS and not (specialist in seen or seen.add(specialist))
    ]


def extract_memory_candidates(message: str) -> list[dict]:
    text = " ".join(message.strip().split())
    candidates = []
    goal_match = re.search(
        r"\b(?:i want to become|i want to be|my goal is|career goal is)\s+([^.!?]{2,120})",
        text,
        re.I,
    )
    if goal_match:
        candidates.append({
            "category": "career_goals",
            "content": goal_match.group(1).strip().rstrip("."),
            "source_type": "student_stated",
        })
    preference_match = re.search(
        r"\b(?:i prefer|i like|i am interested in)\s+([^.!?]{2,120})",
        text,
        re.I,
    )
    if preference_match:
        candidates.append({
            "category": "career_interests",
            "content": preference_match.group(1).strip().rstrip("."),
            "source_type": "student_stated",
        })
    return candidates[:3]


class CareerOrchestrator:
    def __init__(
        self,
        *,
        db: Session,
        student: User,
        ai_service: AIService,
        resume_id: int | None,
        job_id: int | None,
    ):
        self.db = db
        self.student = student
        self.ai_service = ai_service
        self.resume_id = resume_id
        self.job_id = job_id
        self.graph = self._build_graph()

    def _build_graph(self):
        workflow = StateGraph(OrchestrationState)
        workflow.add_node("retrieve", self.retrieve)
        workflow.add_node("route", self.route)
        workflow.add_node("specialists", self.specialists)
        workflow.add_node("synthesize", self.synthesize)
        workflow.set_entry_point("retrieve")
        workflow.add_edge("retrieve", "route")
        workflow.add_edge("route", "specialists")
        workflow.add_edge("specialists", "synthesize")
        workflow.add_edge("synthesize", END)
        return workflow.compile()

    def retrieve(self, state: OrchestrationState) -> OrchestrationState:
        enabled = memory_enabled(self.db, self.student.id)
        memories = retrieve_relevant_memories(
            self.db,
            self.student.id,
            state["message"],
            limit=6,
        )
        return {
            "memories": [
                {
                    "category": memory.category,
                    "content": memory.content,
                    "verification_status": memory.verification_status,
                }
                for memory in memories
            ],
            "memory_enabled": enabled,
            "step_count": 1,
        }

    def route(self, state: OrchestrationState) -> OrchestrationState:
        intent = classify_intent(state["message"])
        selected = validate_specialists(deterministic_specialists(intent))
        return {
            "intent": intent,
            "specialists": selected,
            "step_count": state.get("step_count", 1) + 1,
        }

    def specialists(self, state: OrchestrationState) -> OrchestrationState:
        results = []
        resume = None
        if self.resume_id is not None:
            resume = (
                self.db.query(Resume)
                .filter(
                    Resume.id == self.resume_id,
                    Resume.user_id == self.student.id,
                )
                .first()
            )

        job = None
        if self.job_id is not None:
            job = self.db.query(Job).filter(Job.id == self.job_id).first()

        for specialist in state["specialists"][:MAX_STEPS]:
            try:
                if specialist == "resume_intelligence":
                    if resume is None:
                        results.append({
                            "specialist": specialist,
                            "status": "skipped",
                            "summary": "No owned resume was selected.",
                            "data": {},
                        })
                    else:
                        skills = build_student_skill_profile(
                            self.db,
                            self.student.id,
                            resume,
                        )
                        results.append({
                            "specialist": specialist,
                            "status": "completed",
                            "summary": f"Reviewed evidence from resume {resume.resume_number}.",
                            "data": {
                                "skill_count": len(skills),
                                "verified_count": sum(
                                    skill.verification_status == "verified"
                                    for skill in skills
                                ),
                            },
                        })
                elif specialist == "job_intelligence":
                    if job is None:
                        results.append({
                            "specialist": specialist,
                            "status": "skipped",
                            "summary": "No existing target job was selected.",
                            "data": {},
                        })
                    else:
                        saved_match = None
                        if resume is not None:
                            saved_match = (
                                self.db.query(MatchResult)
                                .filter(
                                    MatchResult.user_id == self.student.id,
                                    MatchResult.resume_id == resume.id,
                                    MatchResult.job_id == job.id,
                                )
                                .first()
                            )
                        results.append({
                            "specialist": specialist,
                            "status": "completed",
                            "summary": f"Reviewed existing job record for {job.title}.",
                            "data": {
                                "job_id": job.id,
                                "saved_match_score": saved_match.final_match
                                if saved_match
                                else None,
                            },
                        })
                elif specialist == "skill_gap_learning":
                    if resume is None and job is None:
                        results.append({
                            "specialist": specialist,
                            "status": "skipped",
                            "summary": "No owned resume or target job was selected.",
                            "data": {},
                        })
                    else:
                        profile = build_student_skill_profile(
                            self.db,
                            self.student.id,
                            resume,
                        )
                        report = build_gap_report(
                            self.db,
                            student_id=self.student.id,
                            resume=resume,
                            profile_skills=profile,
                            jobs=[job] if job else [],
                            career_goal=None,
                        )
                        results.append({
                            "specialist": specialist,
                            "status": "completed",
                            "summary": "Calculated deterministic skill-gap priorities.",
                            "data": {
                                "missing_required": len(report.missing_required),
                                "missing_preferred": len(report.missing_preferred),
                                "priority_count": len(report.priorities),
                            },
                        })
                elif specialist == "career_intelligence":
                    career = CareerIntelligenceService(
                        self.db,
                        self.student.id,
                    )
                    readiness = career.readiness()
                    progress = career.progress()
                    results.append({
                        "specialist": specialist,
                        "status": "completed",
                        "summary": "Unified existing career readiness and progress records.",
                        "data": {
                            "dimension_count": len(readiness.dimensions),
                            "learning_completed": progress.learning_completed,
                            "learning_remaining": progress.learning_remaining,
                        },
                    })
            except Exception:
                results.append({
                    "specialist": specialist,
                    "status": "failed",
                    "summary": "The specialist could not complete safely.",
                    "data": {},
                })

        return {
            "specialist_results": results,
            "partial_result": any(
                result["status"] in {"failed", "skipped"} for result in results
            ),
            "memory_candidates": extract_memory_candidates(state["message"]),
            "step_count": state.get("step_count", 1) + 1,
        }

    def synthesize(self, state: OrchestrationState) -> OrchestrationState:
        completed = [
            result["summary"]
            for result in state["specialist_results"]
            if result["status"] == "completed"
        ]
        sections = []
        if state["memories"]:
            sections.append("Approved student career context")
        if completed:
            sections.append("Specialist findings")
        if state["memory_candidates"]:
            sections.append("Memory approval needed")

        warnings = [
            "One or more specialists did not return a complete result."
        ] if state["partial_result"] else []

        if not completed:
            response = (
                "I could identify the intent, but no specialist result was available. "
                "Select an owned resume or existing job and try again."
            )
        else:
            response = " ".join(completed)
            if state["memories"]:
                response += " Approved student career memory was considered."
            response += " This guidance is advisory and deterministic match scores were not changed."

        return {
            "final_message": response,
            "step_count": state.get("step_count", 1) + 1,
            "error": None,
        }

    async def run(self, message: str) -> dict:
        initial = {
            "request_id": str(uuid.uuid4()),
            "student_id": self.student.id,
            "message": message,
            "resume_id": self.resume_id,
            "job_id": self.job_id,
            "memory_enabled": False,
            "memories": [],
            "intent": "general",
            "specialists": [],
            "specialist_results": [],
            "final_message": "",
            "memory_candidates": [],
            "partial_result": False,
            "step_count": 0,
            "error": None,
        }
        final = await self.graph.ainvoke(initial)
        if final["step_count"] > MAX_STEPS:
            final["error"] = "step_limit"
            final["final_message"] = "The orchestration step limit was reached."
        return final
