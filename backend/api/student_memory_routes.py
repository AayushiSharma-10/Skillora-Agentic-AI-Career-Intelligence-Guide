import logging
import re

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from auth import get_db, require_student
from models import StudentCareerMemory, StudentMemorySetting, User
from student_memory.schemas import (
    MemoryCandidateRequest,
    MemoryResponse,
    MemorySettingsResponse,
    MemorySettingsUpdateRequest,
    MemoryUpdateRequest,
)
from student_memory.service import (
    contains_sensitive_data,
    ensure_memory_setting,
    normalize_memory_content,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/student-memory", tags=["Student career memory"])


def _response(memory: StudentCareerMemory) -> MemoryResponse:
    return MemoryResponse(
        memory_id=memory.id,
        category=memory.category,
        content=memory.content,
        source_type=memory.source_type,
        confidence=memory.confidence,
        verification_status=memory.verification_status,
        status=memory.status,
        created_at=memory.created_at,
        updated_at=memory.updated_at,
        expires_at=memory.expires_at,
    )


def _error(status: int, code: str, message: str):
    return JSONResponse(status_code=status, content={"code": code, "message": message})


@router.get("", response_model=list[MemoryResponse])
def list_student_memories(
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    memories = (
        db.query(StudentCareerMemory)
        .filter(
            StudentCareerMemory.user_id == student.id,
            StudentCareerMemory.status != "rejected",
        )
        .order_by(StudentCareerMemory.updated_at.desc())
        .limit(50)
        .all()
    )
    return [_response(memory) for memory in memories]


@router.post("/candidates", response_model=MemoryResponse)
def create_memory_candidate(
    payload: MemoryCandidateRequest,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    setting = ensure_memory_setting(db, student.id)
    if setting.memory_enabled != 1:
        return _error(
            400,
            "memory_disabled",
            "Enable persistent memory before creating a memory candidate.",
        )
    if contains_sensitive_data(payload.content):
        return _error(
            422,
            "sensitive_memory_excluded",
            "Sensitive personal information cannot be stored as career memory.",
        )

    normalized = normalize_memory_content(payload.content)
    duplicate = (
        db.query(StudentCareerMemory)
        .filter(
            StudentCareerMemory.user_id == student.id,
            StudentCareerMemory.category == payload.category,
            StudentCareerMemory.normalized_content == normalized,
            StudentCareerMemory.status.in_(["pending", "approved"]),
        )
        .first()
    )
    if duplicate is not None:
        return _response(duplicate)

    memory = StudentCareerMemory(
        user_id=student.id,
        category=payload.category,
        content=payload.content,
        normalized_content=normalized,
        source_type=payload.source_type,
        confidence=payload.confidence,
        verification_status="student_confirmed"
        if payload.source_type == "student_stated"
        else "ai_inferred",
        status="pending",
    )
    try:
        db.add(memory)
        db.commit()
        db.refresh(memory)
    except SQLAlchemyError:
        db.rollback()
        logger.exception("Could not store memory candidate")
        return _error(500, "memory_save_failed", "The memory candidate could not be saved.")
    return _response(memory)


@router.post("/{memory_id:int}/approve", response_model=MemoryResponse)
def approve_memory(
    memory_id: int,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    memory = (
        db.query(StudentCareerMemory)
        .filter(
            StudentCareerMemory.id == memory_id,
            StudentCareerMemory.user_id == student.id,
        )
        .first()
    )
    if memory is None:
        return _error(404, "memory_not_found", "Career memory not found.")
    memory.status = "approved"
    db.commit()
    db.refresh(memory)
    return _response(memory)


@router.post("/{memory_id:int}/reject", response_model=MemoryResponse)
def reject_memory(
    memory_id: int,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    memory = (
        db.query(StudentCareerMemory)
        .filter(
            StudentCareerMemory.id == memory_id,
            StudentCareerMemory.user_id == student.id,
        )
        .first()
    )
    if memory is None:
        return _error(404, "memory_not_found", "Career memory not found.")
    memory.status = "rejected"
    db.commit()
    db.refresh(memory)
    return _response(memory)


@router.patch("/{memory_id:int}", response_model=MemoryResponse)
def update_memory(
    memory_id: int,
    payload: MemoryUpdateRequest,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    memory = (
        db.query(StudentCareerMemory)
        .filter(
            StudentCareerMemory.id == memory_id,
            StudentCareerMemory.user_id == student.id,
        )
        .first()
    )
    if memory is None:
        return _error(404, "memory_not_found", "Career memory not found.")
    if contains_sensitive_data(payload.content):
        return _error(
            422,
            "sensitive_memory_excluded",
            "Sensitive personal information cannot be stored as career memory.",
        )
    memory.category = payload.category
    memory.content = payload.content
    memory.normalized_content = normalize_memory_content(payload.content)
    memory.verification_status = "student_confirmed"
    db.commit()
    db.refresh(memory)
    return _response(memory)


@router.post("/{memory_id:int}/archive", response_model=MemoryResponse)
def archive_memory(
    memory_id: int,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    memory = (
        db.query(StudentCareerMemory)
        .filter(
            StudentCareerMemory.id == memory_id,
            StudentCareerMemory.user_id == student.id,
        )
        .first()
    )
    if memory is None:
        return _error(404, "memory_not_found", "Career memory not found.")
    memory.status = "archived"
    db.commit()
    db.refresh(memory)
    return _response(memory)


@router.delete("/{memory_id:int}")
def delete_memory(
    memory_id: int,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    memory = (
        db.query(StudentCareerMemory)
        .filter(
            StudentCareerMemory.id == memory_id,
            StudentCareerMemory.user_id == student.id,
        )
        .first()
    )
    if memory is None:
        return _error(404, "memory_not_found", "Career memory not found.")
    db.delete(memory)
    db.commit()
    return {"deleted": True, "memory_id": memory_id}


@router.get("/settings", response_model=MemorySettingsResponse)
def get_memory_settings(
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    setting = ensure_memory_setting(db, student.id)
    return MemorySettingsResponse(
        memory_enabled=setting.memory_enabled == 1,
        updated_at=setting.updated_at,
    )


@router.patch("/settings", response_model=MemorySettingsResponse)
def update_memory_settings(
    payload: MemorySettingsUpdateRequest,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    setting = ensure_memory_setting(db, student.id)
    setting.memory_enabled = 1 if payload.memory_enabled else 0
    db.commit()
    db.refresh(setting)
    return MemorySettingsResponse(
        memory_enabled=setting.memory_enabled == 1,
        updated_at=setting.updated_at,
    )
