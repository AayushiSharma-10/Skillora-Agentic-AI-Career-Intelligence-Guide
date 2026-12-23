import json
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from career_intelligence.schemas import (
    CareerDataPoint,
    CareerGoalResponse,
    CareerOverviewResponse,
    CareerProgressResponse,
    CareerRecommendation,
    CareerReadinessResponse,
    CareerTimelineEvent,
    ReadinessDimension,
)
from learning_intelligence.profile_service import build_student_skill_profile
from learning_intelligence.gap_service import build_gap_report
from models import (
    CareerGoal,
    LearningActivity,
    LearningGapReport,
    LearningRoadmap,
    MatchResult,
    Resume,
    ResumeIntelligenceReport,
    ResumeSuggestionDecision,
    StudentCareerMemory,
)
from resume_intelligence.schemas import ResumeIntelligenceData
from student_memory.service import memory_enabled


def _json_list(value: str | None) -> list[str]:
    try:
        parsed = json.loads(value or "[]")
    except json.JSONDecodeError:
        return []
    return [item for item in parsed if isinstance(item, str)] if isinstance(parsed, list) else []


def _latest_resume(db: Session, student_id: int) -> Resume | None:
    return (
        db.query(Resume)
        .filter(Resume.user_id == student_id)
        .order_by(Resume.resume_number.desc())
        .first()
    )


def _latest_resume_report(db: Session, student_id: int, resume_id: int | None):
    if resume_id is None:
        return None
    return (
        db.query(ResumeIntelligenceReport)
        .filter(
            ResumeIntelligenceReport.user_id == student_id,
            ResumeIntelligenceReport.resume_id == resume_id,
        )
        .order_by(ResumeIntelligenceReport.created_at.desc())
        .first()
    )


def _evidence(label: str, value: str, source: str, classification: str, timestamp=None):
    return CareerDataPoint(
        label=label,
        value=value,
        source=source,
        classification=classification,
        timestamp=timestamp,
    )


class CareerIntelligenceService:
    def __init__(self, db: Session, student_id: int):
        self.db = db
        self.student_id = student_id
        self.resume = _latest_resume(db, student_id)

    def profile_skills(self):
        return build_student_skill_profile(
            self.db,
            self.student_id,
            self.resume,
        )

    def _goal_response(self, goal: CareerGoal) -> CareerGoalResponse:
        return CareerGoalResponse(
            goal_id=goal.id,
            title=goal.title,
            description=goal.description,
            target_role=goal.target_role,
            target_skill=goal.target_skill,
            target_date=goal.target_date,
            roadmap_id=goal.roadmap_id,
            status=goal.status,
            completion_evidence=goal.completion_evidence,
            completed_at=goal.completed_at,
            created_at=goal.created_at,
            updated_at=goal.updated_at,
        )

    def overview(self) -> CareerOverviewResponse:
        goals = (
            self.db.query(CareerGoal)
            .filter(
                CareerGoal.user_id == self.student_id,
                CareerGoal.status != "archived",
            )
            .order_by(CareerGoal.updated_at.desc())
            .limit(10)
            .all()
        )
        profile = self.profile_skills()
        matches = (
            self.db.query(MatchResult)
            .filter(MatchResult.user_id == self.student_id)
            .all()
        )
        jobs = {match.job_id for match in matches}
        activities = (
            self.db.query(LearningActivity)
            .filter(LearningActivity.user_id == self.student_id)
            .all()
        )
        latest_gap = (
            self.db.query(LearningGapReport)
            .filter(LearningGapReport.user_id == self.student_id)
            .order_by(LearningGapReport.created_at.desc())
            .first()
        )
        missing = []
        if latest_gap:
            try:
                from learning_intelligence.schemas import SkillGapReportData
                gap = SkillGapReportData.model_validate_json(latest_gap.report_json)
                missing = [item.skill_name for item in gap.missing_required]
            except Exception:
                missing = []

        resume_report = _latest_resume_report(
            self.db,
            self.student_id,
            self.resume.id if self.resume else None,
        )
        resume_status = (
            "Resume Intelligence report available"
            if resume_report
            else "Resume data unavailable"
        )
        return CareerOverviewResponse(
            current_goals=[self._goal_response(goal) for goal in goals],
            target_roles=[
                goal.target_role
                for goal in goals
                if goal.target_role
            ],
            resume_status=resume_status,
            demonstrated_skills=[
                item.skill_name
                for item in profile
                if item.verification_status in {"verified", "student_entered"}
            ],
            missing_required_skills=missing[:20],
            saved_job_count=len(jobs),
            saved_match_count=len(matches),
            learning_completed=sum(
                activity.status == "completed" for activity in activities
            ),
            learning_remaining=sum(
                activity.status != "completed" for activity in activities
            ),
            project_evidence_count=sum(
                1
                for activity in activities
                if (activity.project_evidence or "").strip()
            ),
        )

    def progress(self) -> CareerProgressResponse:
        activities = (
            self.db.query(LearningActivity)
            .filter(LearningActivity.user_id == self.student_id)
            .all()
        )
        goals = (
            self.db.query(CareerGoal)
            .filter(CareerGoal.user_id == self.student_id)
            .all()
        )
        resume_decisions = (
            self.db.query(ResumeSuggestionDecision)
            .join(
                ResumeIntelligenceReport,
                ResumeSuggestionDecision.report_id == ResumeIntelligenceReport.id,
            )
            .filter(
                ResumeIntelligenceReport.user_id == self.student_id,
                ResumeSuggestionDecision.decision == "accepted",
            )
            .count()
        )
        profile = self.profile_skills()
        completed = sum(activity.status == "completed" for activity in activities)
        in_progress = sum(activity.status == "in_progress" for activity in activities)
        remaining = sum(activity.status == "not_started" for activity in activities)
        goals_completed = sum(goal.status == "completed" for goal in goals)
        goals_active = sum(
            goal.status in {"not_started", "in_progress", "paused"}
            for goal in goals
        )
        trend_note = (
            "Sufficient recent learning and goal activity is not yet available for a meaningful trend."
            if completed == 0 and in_progress == 0 and not goals_completed
            else "Progress is based on actual completed activities, project evidence, and student-confirmed goals."
        )
        return CareerProgressResponse(
            resume_improvements_approved=resume_decisions,
            learning_completed=completed,
            learning_in_progress=in_progress,
            learning_remaining=remaining,
            skills_with_evidence=[
                item.skill_name
                for item in profile
                if item.verification_status in {"verified", "student_entered"}
            ],
            project_evidence_count=sum(
                1
                for activity in activities
                if (activity.project_evidence or "").strip()
            ),
            goals_completed=goals_completed,
            goals_active=goals_active,
            trend_note=trend_note,
        )

    def timeline(self, limit: int = 50) -> list[CareerTimelineEvent]:
        events: list[CareerTimelineEvent] = []

        if self.resume:
            events.append(CareerTimelineEvent(
                event_id=f"resume-upload-{self.resume.id}",
                event_type="resume_uploaded",
                title="Resume uploaded",
                description=f"Resume {self.resume.resume_number} was added.",
                occurred_at=self.resume.uploaded_at,
                source="Resume",
                actor="student",
            ))

        reports = (
            self.db.query(ResumeIntelligenceReport)
            .filter(ResumeIntelligenceReport.user_id == self.student_id)
            .order_by(ResumeIntelligenceReport.created_at.desc())
            .all()
        )
        for report in reports:
            events.append(CareerTimelineEvent(
                event_id=f"resume-analysis-{report.id}",
                event_type="resume_analysis_completed",
                title="Resume analysis completed",
                description="A Resume Intelligence report was created.",
                occurred_at=report.created_at,
                source=f"ResumeIntelligenceReport:{report.id}",
                actor="system",
            ))

        decisions = (
            self.db.query(ResumeSuggestionDecision)
            .join(
                ResumeIntelligenceReport,
                ResumeSuggestionDecision.report_id == ResumeIntelligenceReport.id,
            )
            .filter(
                ResumeIntelligenceReport.user_id == self.student_id,
                ResumeSuggestionDecision.decision == "accepted",
            )
            .all()
        )
        for decision in decisions:
            events.append(CareerTimelineEvent(
                event_id=f"resume-suggestion-{decision.id}",
                event_type="resume_improvement_approved",
                title="Resume improvement approved",
                description="A resume improvement suggestion was marked accepted.",
                occurred_at=decision.updated_at,
                source=f"ResumeSuggestionDecision:{decision.id}",
                actor="student",
            ))

        matches = (
            self.db.query(MatchResult)
            .filter(MatchResult.user_id == self.student_id)
            .order_by(MatchResult.updated_at.desc())
            .all()
        )
        for match in matches:
            events.append(CareerTimelineEvent(
                event_id=f"job-match-{match.id}",
                event_type="job_match_created",
                title="Job match recorded",
                description="A deterministic job match was saved or refreshed.",
                occurred_at=match.updated_at,
                source=f"MatchResult:{match.id}",
                actor="system",
            ))

        roadmaps = (
            self.db.query(LearningRoadmap)
            .filter(LearningRoadmap.user_id == self.student_id)
            .order_by(LearningRoadmap.created_at.desc())
            .all()
        )
        for roadmap in roadmaps:
            events.append(CareerTimelineEvent(
                event_id=f"roadmap-{roadmap.id}",
                event_type="learning_roadmap_created",
                title="Learning roadmap created",
                description="A learning roadmap was generated.",
                occurred_at=roadmap.created_at,
                source=f"LearningRoadmap:{roadmap.id}",
                actor="system",
            ))

        activities = (
            self.db.query(LearningActivity)
            .filter(LearningActivity.user_id == self.student_id)
            .order_by(LearningActivity.updated_at.desc())
            .all()
        )
        for activity in activities:
            if activity.status == "completed":
                events.append(CareerTimelineEvent(
                    event_id=f"activity-completed-{activity.id}",
                    event_type="learning_activity_completed",
                    title=f"Completed {activity.skill_name}",
                    description="The student explicitly confirmed the activity completion.",
                    occurred_at=activity.completed_at or activity.updated_at,
                    source=f"LearningActivity:{activity.id}",
                    actor="student",
                ))
            elif activity.status == "in_progress":
                events.append(CareerTimelineEvent(
                    event_id=f"activity-started-{activity.id}",
                    event_type="learning_activity_started",
                    title=f"Started {activity.skill_name}",
                    description="The learning activity is marked in progress.",
                    occurred_at=activity.updated_at,
                    source=f"LearningActivity:{activity.id}",
                    actor="student",
                ))
            if (activity.project_evidence or "").strip():
                events.append(CareerTimelineEvent(
                    event_id=f"project-evidence-{activity.id}",
                    event_type="project_evidence_submitted",
                    title="Project evidence submitted",
                    description="Student-provided project evidence was saved.",
                    occurred_at=activity.updated_at,
                    source=f"LearningActivity:{activity.id}",
                    actor="student",
                ))

        goals = (
            self.db.query(CareerGoal)
            .filter(CareerGoal.user_id == self.student_id)
            .order_by(CareerGoal.updated_at.desc())
            .all()
        )
        for goal in goals:
            events.append(CareerTimelineEvent(
                event_id=f"career-goal-{goal.id}",
                event_type="career_goal_updated",
                title=f"Career goal updated: {goal.title}",
                description=f"Goal status is {goal.status.replace('_', ' ')}.",
                occurred_at=goal.updated_at,
                source=f"CareerGoal:{goal.id}",
                actor="student",
            ))
            if goal.status == "completed" and goal.completed_at:
                events.append(CareerTimelineEvent(
                    event_id=f"career-goal-completed-{goal.id}",
                    event_type="career_goal_completed",
                    title=f"Career goal completed: {goal.title}",
                    description="The student explicitly confirmed goal completion.",
                    occurred_at=goal.completed_at,
                    source=f"CareerGoal:{goal.id}",
                    actor="student",
                ))

        memories = (
            self.db.query(StudentCareerMemory)
            .filter(
                StudentCareerMemory.user_id == self.student_id,
                StudentCareerMemory.status != "rejected",
            )
            .order_by(StudentCareerMemory.updated_at.desc())
            .all()
        )
        if memory_enabled(self.db, self.student_id):
            for memory in memories:
                events.append(CareerTimelineEvent(
                    event_id=f"career-memory-{memory.id}",
                    event_type="career_memory_updated",
                    title=f"Career memory updated: {memory.category.replace('_', ' ')}",
                    description="An approved or pending student career memory was updated.",
                    occurred_at=memory.updated_at,
                    source=f"StudentCareerMemory:{memory.id}",
                    actor="student",
                ))

        events.sort(
            key=lambda event: event.occurred_at or datetime.min.replace(tzinfo=timezone.utc),
            reverse=True,
        )
        return events[:limit]

    def recommendations(self) -> list[CareerRecommendation]:
        recommendations: list[CareerRecommendation] = []
        readiness = self.readiness()
        readiness_by_name = {
            dimension.name: dimension
            for dimension in readiness.dimensions
        }

        resume_dimension = readiness_by_name["Resume readiness"]
        if resume_dimension.status in {"Needs attention", "Developing", "Insufficient data"}:
            recommendations.append(CareerRecommendation(
                recommendation_id="resume-intelligence-review",
                title="Review your resume evidence",
                explanation="Run or review Resume Intelligence before relying on an incomplete resume profile.",
                supporting_evidence=resume_dimension.supporting_evidence,
                dimension="Resume readiness",
                priority="high" if resume_dimension.status == "Insufficient data" else "medium",
                suggested_next_step="Open Resume Intelligence and review its evidence-backed suggestions.",
                source_record="ResumeIntelligenceReport",
            ))

        skill_dimension = readiness_by_name["Skill readiness"]
        if skill_dimension.status in {"Needs attention", "Developing", "Insufficient data"}:
            recommendations.append(CareerRecommendation(
                recommendation_id="skill-gap-review",
                title="Review missing required skills",
                explanation="The current profile indicates required skill evidence or a gap report is incomplete.",
                supporting_evidence=skill_dimension.supporting_evidence,
                dimension="Skill readiness",
                priority="high",
                suggested_next_step="Select a target job and generate a skill-gap report.",
                source_record="LearningGapReport",
            ))

        activities = (
            self.db.query(LearningActivity)
            .filter(
                LearningActivity.user_id == self.student_id,
                LearningActivity.status != "completed",
            )
            .order_by(LearningActivity.sequence.asc())
            .all()
        )
        if activities:
            activity = activities[0]
            recommendations.append(CareerRecommendation(
                recommendation_id=f"learning-activity-{activity.id}",
                title=f"Continue {activity.skill_name}",
                explanation="This unfinished activity is linked to an existing learning roadmap.",
                supporting_evidence=[
                    _evidence(
                        "Learning activity",
                        activity.learning_objective,
                        f"LearningActivity:{activity.id}",
                        "historical",
                        activity.updated_at,
                    )
                ],
                dimension="Learning progress",
                priority="high",
                suggested_next_step="Open the learning dashboard and work through the next practical exercise.",
                source_record=f"LearningActivity:{activity.id}",
            ))

        portfolio_dimension = readiness_by_name["Portfolio readiness"]
        if portfolio_dimension.status == "Insufficient data":
            recommendations.append(CareerRecommendation(
                recommendation_id="portfolio-evidence",
                title="Add project evidence",
                explanation="No actual portfolio or project evidence is currently recorded.",
                supporting_evidence=[],
                dimension="Portfolio readiness",
                priority="medium",
                suggested_next_step="Complete an existing learning activity and attach project evidence.",
                source_record="LearningActivity.project_evidence",
            ))

        goals = (
            self.db.query(CareerGoal)
            .filter(
                CareerGoal.user_id == self.student_id,
                CareerGoal.status.in_(["not_started", "in_progress", "paused"]),
            )
            .order_by(CareerGoal.updated_at.desc())
            .all()
        )
        if goals:
            goal = goals[0]
            recommendations.append(CareerRecommendation(
                recommendation_id=f"career-goal-{goal.id}",
                title=f"Review career goal: {goal.title}",
                explanation="This active goal does not yet have completed status.",
                supporting_evidence=[
                    _evidence(
                        "Career goal",
                        goal.title,
                        f"CareerGoal:{goal.id}",
                        "student_entered",
                        goal.updated_at,
                    )
                ],
                dimension="Career goal alignment",
                priority="medium",
                suggested_next_step="Update the goal progress or complete it with evidence.",
                source_record=f"CareerGoal:{goal.id}",
            ))

        priority_order = {"high": 0, "medium": 1, "low": 2}
        recommendations.sort(
            key=lambda item: priority_order[item.priority]
        )
        return recommendations[:10]

    def readiness(self) -> CareerReadinessResponse:
        resume_report = _latest_resume_report(
            self.db,
            self.student_id,
            self.resume.id if self.resume else None,
        )
        report_data = None
        if resume_report:
            try:
                report_data = ResumeIntelligenceData.model_validate_json(
                    resume_report.report_json
                )
            except Exception:
                report_data = None

        profile = self.profile_skills()
        dimensions: list[ReadinessDimension] = []

        resume_evidence = []
        if report_data:
            resume_evidence.append(
                _evidence(
                    "Resume content quality",
                    str(report_data.quality.overall_score)
                    if report_data.quality.overall_score is not None
                    else "Not scored",
                    f"resume_intelligence_report:{resume_report.id}",
                    "extracted",
                    resume_report.created_at,
                )
            )
            resume_status = (
                "Strong"
                if report_data.quality.overall_score is not None
                and report_data.quality.overall_score >= 75
                else "Developing"
                if report_data.quality.overall_score is not None
                else "Insufficient data"
            )
        else:
            resume_status = "Insufficient data"
        dimensions.append(
            ReadinessDimension(
                name="Resume readiness",
                status=resume_status,
                supporting_evidence=resume_evidence,
                missing_information=["A current Resume Intelligence report."]
                if not report_data
                else [],
                recommended_improvements=[
                    "Review the resume report and add supported project or experience evidence."
                ]
                if report_data
                else ["Upload an extractable resume and run Resume Intelligence."],
                sources=["Resume Intelligence"]
                if report_data
                else ["No resume report"],
                last_updated=resume_report.created_at if resume_report else None,
                explanation="This dimension summarizes machine-extracted resume evidence and the existing transparent quality rubric; visual formatting is not assessed.",
            )
        )

        matches = (
            self.db.query(MatchResult)
            .filter(MatchResult.user_id == self.student_id)
            .all()
        )
        latest_gap = (
            self.db.query(LearningGapReport)
            .filter(LearningGapReport.user_id == self.student_id)
            .order_by(LearningGapReport.created_at.desc())
            .first()
        )
        gap_data = None
        if latest_gap:
            try:
                from learning_intelligence.schemas import SkillGapReportData
                gap_data = SkillGapReportData.model_validate_json(
                    latest_gap.report_json
                )
            except Exception:
                gap_data = None

        skill_evidence = [
            _evidence(
                "Demonstrated skill",
                item.skill_name,
                item.evidence_source,
                "verified"
                if item.verification_status == "verified"
                else "student_entered"
                if item.verification_status == "student_entered"
                else "inferred",
                None,
            )
            for item in profile
            if item.verification_status in {"verified", "student_entered"}
        ][:12]
        skill_missing = (
            [item.skill_name for item in gap_data.missing_required]
            if gap_data
            else []
        )
        if gap_data:
            skill_status = (
                "Strong"
                if not skill_missing and gap_data.already_demonstrated
                else "Developing"
                if gap_data.already_demonstrated
                else "Needs attention"
            )
        else:
            skill_status = "Insufficient data"
        dimensions.append(
            ReadinessDimension(
                name="Skill readiness",
                status=skill_status,
                supporting_evidence=skill_evidence,
                missing_information=["An owned skill-gap report."]
                if not gap_data
                else [],
                recommended_improvements=[
                    f"Develop evidence for {skill_missing[0]}."
                ]
                if skill_missing
                else ["Create a skill-gap analysis for a selected job."],
                sources=["Resume evidence", "Saved matches", "Skill Gap reports"]
                if gap_data
                else ["Student profile"],
                last_updated=latest_gap.created_at if latest_gap else None,
                explanation="Required and preferred gaps are shown separately; missing evidence is not proof of inability.",
            )
        )

        match_evidence = [
            _evidence(
                "Saved deterministic match",
                f"{match.final_match:.2f}",
                f"match_result:{match.id}",
                "historical",
                match.updated_at,
            )
            for match in sorted(
                matches,
                key=lambda item: item.final_match,
                reverse=True,
            )[:8]
        ]
        job_status = (
            "Strong"
            if match_evidence and max(match.final_match for match in matches) >= 75
            else "Developing"
            if match_evidence
            else "Insufficient data"
        )
        dimensions.append(
            ReadinessDimension(
                name="Job alignment",
                status=job_status,
                supporting_evidence=match_evidence,
                missing_information=["Existing saved job matches."]
                if not matches
                else [],
                recommended_improvements=["Run matching for a relevant selected job."]
                if not matches
                else ["Review the highest-ranked saved match and close missing requirements."],
                sources=["MatchResult", "Job records"]
                if matches
                else ["No saved match"],
                last_updated=max(
                    (match.updated_at for match in matches),
                    default=None,
                ),
                explanation="Existing deterministic match scores are displayed unchanged; no replacement score is generated.",
            )
        )

        activities = (
            self.db.query(LearningActivity)
            .filter(
                LearningActivity.user_id == self.student_id,
            )
            .all()
        )
        completed = sum(activity.status == "completed" for activity in activities)
        remaining = sum(activity.status != "completed" for activity in activities)
        learning_status = (
            "Strong"
            if remaining == 0 and completed > 0
            else "Developing"
            if completed or activities
            else "Insufficient data"
        )
        learning_evidence = [
            _evidence(
                "Learning activity",
                activity.skill_name,
                f"learning_activity:{activity.id}",
                "student_entered"
                if activity.status == "completed"
                else "historical",
                activity.updated_at,
            )
            for activity in activities
            if activity.status == "completed"
        ][:10]
        dimensions.append(
            ReadinessDimension(
                name="Learning progress",
                status=learning_status,
                supporting_evidence=learning_evidence,
                missing_information=["A learning roadmap and activity history."]
                if not activities
                else [],
                recommended_improvements=["Continue the earliest unfinished roadmap activity."]
                if remaining
                else ["Create another evidence-based learning goal."],
                sources=["LearningActivity", "LearningRoadmap"]
                if activities
                else ["No learning records"],
                last_updated=max(
                    (activity.updated_at for activity in activities),
                    default=None,
                ),
                explanation="Completion requires explicit student confirmation; completed activities do not prove expert proficiency.",
            )
        )

        project_evidence_count = sum(
            1
            for activity in activities
            if (activity.project_evidence or "").strip()
        )
        portfolio_status = (
            "Developing"
            if project_evidence_count
            else "Insufficient data"
        )
        portfolio_evidence = [
            _evidence(
                "Portfolio evidence",
                activity.project_evidence or "",
                f"learning_activity:{activity.id}",
                "student_entered",
                activity.updated_at,
            )
            for activity in activities
            if (activity.project_evidence or "").strip()
        ][:10]
        dimensions.append(
            ReadinessDimension(
                name="Portfolio readiness",
                status=portfolio_status,
                supporting_evidence=portfolio_evidence,
                missing_information=["Project or portfolio evidence."]
                if project_evidence_count == 0
                else [],
                recommended_improvements=["Add project evidence to an existing learning activity."],
                sources=["LearningActivity.project_evidence"]
                if project_evidence_count
                else ["No project evidence"],
                last_updated=max(
                    (
                        activity.updated_at
                        for activity in activities
                        if (activity.project_evidence or "").strip()
                    ),
                    default=None,
                ),
                explanation="Only actual project-evidence fields are considered.",
            )
        )

        enabled = memory_enabled(self.db, self.student_id)
        goals = (
            self.db.query(CareerGoal)
            .filter(CareerGoal.user_id == self.student_id)
            .all()
        )
        goal_evidence = [
            _evidence(
                "Career goal",
                goal.title,
                f"career_goal:{goal.id}",
                "student_entered",
                goal.updated_at,
            )
            for goal in goals
            if goal.status != "archived"
        ][:10]
        goal_status = (
            "Developing"
            if enabled and goal_evidence
            else "Insufficient data"
        )
        dimensions.append(
            ReadinessDimension(
                name="Career goal alignment",
                status=goal_status,
                supporting_evidence=goal_evidence,
                missing_information=["Persistent memory and an active career goal."]
                if not (enabled and goal_evidence)
                else [],
                recommended_improvements=["Define or update a career goal and target role."]
                if not goal_evidence
                else ["Review goal progress and the next learning action."],
                sources=["CareerGoal", "StudentCareerMemory"]
                if enabled
                else ["Memory disabled"],
                last_updated=max(
                    (goal.updated_at for goal in goals),
                    default=None,
                )
                if goals
                else None,
                explanation="Approved memory is considered only while memory is enabled.",
            )
        )

        return CareerReadinessResponse(
            dimensions=dimensions,
            limitation="These dimensions are internal development indicators, not employment predictions or scientifically validated readiness scores.",
        )
