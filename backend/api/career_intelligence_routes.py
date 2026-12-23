import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from auth import get_db, require_student
from career_intelligence.schemas import (
    CareerGoalCompleteRequest,
    CareerGoalCreateRequest,
    CareerGoalResponse,
    CareerGoalUpdateRequest,
    CareerProgressResponse,
    CareerRecommendation,
    CareerReadinessResponse,
    CareerOverviewResponse,
    CareerTimelineEvent,
)
from career_intelligence.service import CareerIntelligenceService
from models import CareerGoal, LearningRoadmap, User

logger = logging.getLogger(__name__)
career_router = APIRouter(prefix="/career-intelligence", tags=["Career intelligence"])
goal_router = APIRouter(prefix="/career-goals", tags=["Career goals"])


def _error(status: int, code: str, message: str):
    return JSONResponse(status_code=status, content={"code": code, "message": message})


def _goal_response(goal: CareerGoal) -> CareerGoalResponse:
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


@career_router.get("/overview", response_model=CareerOverviewResponse)
def career_overview(
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    return CareerIntelligenceService(db, student.id).overview()


@career_router.get("/readiness", response_model=CareerReadinessResponse)
def career_readiness(
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    return CareerIntelligenceService(db, student.id).readiness()


@career_router.get("/progress", response_model=CareerProgressResponse)
def career_progress(
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    return CareerIntelligenceService(db, student.id).progress()


@career_router.get("/timeline", response_model=list[CareerTimelineEvent])
def career_timeline(
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    return CareerIntelligenceService(db, student.id).timeline(limit=50)


@career_router.get("/recommendations", response_model=list[CareerRecommendation])
def career_recommendations(
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    return CareerIntelligenceService(db, student.id).recommendations()


@goal_router.get("", response_model=list[CareerGoalResponse])
def list_career_goals(
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    goals = (
        db.query(CareerGoal)
        .filter(CareerGoal.user_id == student.id)
        .order_by(CareerGoal.updated_at.desc())
        .all()
    )
    return [_goal_response(goal) for goal in goals]


@goal_router.post("", response_model=CareerGoalResponse)
def create_career_goal(
    payload: CareerGoalCreateRequest,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    if payload.roadmap_id:
        roadmap = (
            db.query(LearningRoadmap)
            .filter(
                LearningRoadmap.id == payload.roadmap_id,
                LearningRoadmap.user_id == student.id,
            )
            .first()
        )
        if roadmap is None:
            return _error(404, "roadmap_not_found", "Learning roadmap not found.")
    goal = CareerGoal(
        user_id=student.id,
        title=payload.title,
        description=payload.description,
        target_role=payload.target_role,
        target_skill=payload.target_skill,
        target_date=payload.target_date,
        roadmap_id=payload.roadmap_id,
        status="not_started",
    )
    try:
        db.add(goal)
        db.commit()
        db.refresh(goal)
    except SQLAlchemyError:
        db.rollback()
        logger.exception("Could not create career goal")
        return _error(500, "career_goal_save_failed", "The career goal could not be saved.")
    return _goal_response(goal)


@goal_router.get("/{goal_id}", response_model=CareerGoalResponse)
def get_career_goal(
    goal_id: int,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    goal = (
        db.query(CareerGoal)
        .filter(
            CareerGoal.id == goal_id,
            CareerGoal.user_id == student.id,
        )
        .first()
    )
    if goal is None:
        return _error(404, "career_goal_not_found", "Career goal not found.")
    return _goal_response(goal)


@goal_router.patch("/{goal_id}", response_model=CareerGoalResponse)
def update_career_goal(
    goal_id: int,
    payload: CareerGoalUpdateRequest,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    goal = (
        db.query(CareerGoal)
        .filter(
            CareerGoal.id == goal_id,
            CareerGoal.user_id == student.id,
        )
        .first()
    )
    if goal is None:
        return _error(404, "career_goal_not_found", "Career goal not found.")
    if goal.status == "completed" and payload.status not in {None, "archived"}:
        return _error(
            422,
            "invalid_goal_transition",
            "A completed goal can only be archived or left unchanged.",
        )
    if payload.roadmap_id:
        roadmap = (
            db.query(LearningRoadmap)
            .filter(
                LearningRoadmap.id == payload.roadmap_id,
                LearningRoadmap.user_id == student.id,
            )
            .first()
        )
        if roadmap is None:
            return _error(404, "roadmap_not_found", "Learning roadmap not found.")

    for field in (
        "title",
        "description",
        "target_role",
        "target_skill",
        "target_date",
        "roadmap_id",
        "status",
    ):
        value = getattr(payload, field)
        if value is not None:
            setattr(goal, field, value)
    if payload.status == "completed":
        return _error(
            400,
            "completion_confirmation_required",
            "Use the completion endpoint to confirm goal completion.",
        )
    try:
        db.commit()
        db.refresh(goal)
    except SQLAlchemyError:
        db.rollback()
        return _error(500, "career_goal_update_failed", "The career goal could not be updated.")
    return _goal_response(goal)


@goal_router.post("/{goal_id}/complete", response_model=CareerGoalResponse)
def complete_career_goal(
    goal_id: int,
    payload: CareerGoalCompleteRequest,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    goal = (
        db.query(CareerGoal)
        .filter(
            CareerGoal.id == goal_id,
            CareerGoal.user_id == student.id,
        )
        .first()
    )
    if goal is None:
        return _error(404, "career_goal_not_found", "Career goal not found.")
    if not payload.completion_confirmed:
        return _error(
            400,
            "completion_confirmation_required",
            "The student must explicitly confirm goal completion.",
        )
    goal.status = "completed"
    goal.completion_evidence = payload.completion_evidence
    goal.completed_at = datetime.now(timezone.utc)
    try:
        db.commit()
        db.refresh(goal)
    except SQLAlchemyError:
        db.rollback()
        return _error(500, "career_goal_complete_failed", "The career goal could not be completed.")
    return _goal_response(goal)


@goal_router.post("/{goal_id}/archive", response_model=CareerGoalResponse)
def archive_career_goal(
    goal_id: int,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    goal = (
        db.query(CareerGoal)
        .filter(
            CareerGoal.id == goal_id,
            CareerGoal.user_id == student.id,
        )
        .first()
    )
    if goal is None:
        return _error(404, "career_goal_not_found", "Career goal not found.")
    goal.status = "archived"
    try:
        db.commit()
        db.refresh(goal)
    except SQLAlchemyError:
        db.rollback()
        return _error(500, "career_goal_archive_failed", "The career goal could not be archived.")
    return _goal_response(goal)
