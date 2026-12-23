from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
from uuid import uuid4

import jwt
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pwdlib import PasswordHash
from pypdf.errors import PdfReadError
from sqlalchemy import text
from sqlalchemy.orm import Session, joinedload

from auth import get_db, require_admin, require_student
from config import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    ADMIN_SECRET,
    JWT_ALGORITHM,
    JWT_SECRET,
    MAX_UPLOAD_BYTES,
)
from database import engine
from job_service import search_job_records
from match_service import build_match_result
from models import (
    Job,
    LearningActivity,
    LearningRoadmap,
    MatchResult,
    Resume,
    ResumeIntelligenceReport,
    ResumeSuggestionDecision,
    StudentSkillEvidence,
    User,
)
from resume_parser import extract_text_from_pdf
from schemas import AdminCreate, JobCreate, JobUpdate, UserCreate, UserLogin
from skill_extractor import extract_skills

router = APIRouter()
UPLOAD_DIRECTORY = Path(__file__).resolve().parents[1] / "uploads"

password_hash = PasswordHash.recommended()


def issue_token(user: User) -> dict:
    expiration = datetime.now(timezone.utc) + timedelta(
        minutes=ACCESS_TOKEN_EXPIRE_MINUTES
    )
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "exp": expiration,
    }
    token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
    return {
        "access_token": token,
        "token_type": "bearer",
        "role": user.role,
        "name": user.name,
        "user_id": user.id,
    }


def get_student_resume(resume_id: int, user: User, db: Session) -> Resume:
    resume = (
        db.query(Resume)
        .filter(Resume.id == resume_id, Resume.user_id == user.id)
        .first()
    )
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")
    return resume


def next_resume_number(user_id: int, db: Session) -> int:
    latest = (
        db.query(Resume)
        .filter(Resume.user_id == user_id)
        .order_by(Resume.resume_number.desc())
        .first()
    )
    return 1 if latest is None else latest.resume_number + 1


def save_match_result(user_id: int, result: dict, db: Session) -> MatchResult:
    existing = (
        db.query(MatchResult)
        .filter(
            MatchResult.user_id == user_id,
            MatchResult.resume_id == result["resume_id"],
            MatchResult.job_id == result["job_id"],
        )
        .first()
    )

    payload = {
        "skill_match": result["skill_match"],
        "semantic_match": result["semantic_match"],
        "final_match": result["final_match"],
        "matched_skills": json.dumps(result["matched_skills"]),
        "missing_skills": json.dumps(result["missing_skills"]),
        "recommendations": json.dumps(result["recommendations"]),
        "roadmap": json.dumps(result["roadmap"]),
    }

    if existing:
        for key, value in payload.items():
            setattr(existing, key, value)
        db.commit()
        db.refresh(existing)
        return existing

    match = MatchResult(
        user_id=user_id,
        resume_id=result["resume_id"],
        job_id=result["job_id"],
        **payload,
    )
    db.add(match)
    db.commit()
    db.refresh(match)
    return match


def serialize_resume(resume: Resume) -> dict:
    return {
        "resume_id": resume.id,
        "resume_number": resume.resume_number,
        "filename": resume.filename,
        "skills": json.loads(resume.skills or "[]"),
        "uploaded_at": resume.uploaded_at.isoformat() if resume.uploaded_at else None,
    }


def serialize_job(job: Job) -> dict:
    return {
        "job_id": job.id,
        "title": job.title,
        "description": job.description,
        "required_skills": json.loads(job.required_skills or "[]"),
        "company": job.company,
        "location": job.location,
        "work_type": job.work_type,
        "salary_range": job.salary_range,
        "created_at": job.created_at.isoformat() if job.created_at else None,
    }


def run_auto_match(resume: Resume, student_id: int, db: Session, limit: int) -> dict:
    jobs = db.query(Job).order_by(Job.created_at.desc()).all()

    if not jobs:
        return {
            "resume_id": resume.id,
            "resume_number": resume.resume_number,
            "total_jobs_scanned": 0,
            "matches": [],
            "message": "No jobs available in the database yet.",
        }

    matches = []
    for job in jobs:
        result = build_match_result(resume, job)
        saved = save_match_result(student_id, result, db)
        matches.append({**result, "match_id": saved.id})

    matches.sort(key=lambda item: item["final_match"], reverse=True)
    return {
        "resume_id": resume.id,
        "resume_number": resume.resume_number,
        "total_jobs_scanned": len(jobs),
        "matches": matches[:limit],
    }


def serialize_match_record(match: MatchResult) -> dict:
    job_obj = match.job
    return {
        "match_id": match.id,
        "resume_id": match.resume_id,
        "resume_number": match.resume.resume_number if match.resume else None,
        "job_id": match.job_id,
        "job_title": job_obj.title if job_obj else "",
        "skill_match": match.skill_match,
        "semantic_match": match.semantic_match,
        "final_match": match.final_match,
        "matched_skills": json.loads(match.matched_skills or "[]"),
        "missing_skills": json.loads(match.missing_skills or "[]"),
        "recommendations": json.loads(match.recommendations or "[]"),
        "roadmap": json.loads(match.roadmap or "{}"),
        "updated_at": match.updated_at.isoformat() if match.updated_at else None,
    }


@router.get("/")
def root():
    return {"message": "Skillora API is running!"}


@router.get("/health")
def health_check():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "healthy", "database": "connected"}
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Database unavailable",
        ) from exc


@router.get("/public/stats")
def public_stats(db: Session = Depends(get_db)):
    return {
        "jobs_in_database": db.query(Job).count(),
        "students_registered": db.query(User).filter(User.role == "student").count(),
        "resumes_uploaded": db.query(Resume).count(),
    }


@router.post("/student/register")
def register_student(user: UserCreate, db: Session = Depends(get_db)):
    existing_user = db.query(User).filter(User.email == user.email).first()
    if existing_user:
        raise HTTPException(status_code=400, detail="Email already registered")

    new_user = User(
        name=user.name,
        email=user.email,
        password_hash=password_hash.hash(user.password),
        role="student",
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    return {
        "message": "Student registered successfully",
        "user_id": new_user.id,
        **issue_token(new_user),
    }


@router.post("/student/login")
def login_student(user: UserLogin, db: Session = Depends(get_db)):
    existing_user = db.query(User).filter(User.email == user.email).first()
    if not existing_user or existing_user.role != "student":
        raise HTTPException(status_code=401, detail="Invalid student credentials")
    if not password_hash.verify(user.password, existing_user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid student credentials")
    return issue_token(existing_user)


@router.post("/admin/register")
def register_admin(admin: AdminCreate, db: Session = Depends(get_db)):
    if admin.admin_secret != ADMIN_SECRET:
        raise HTTPException(status_code=403, detail="Invalid admin secret")

    existing_user = db.query(User).filter(User.email == admin.email).first()
    if existing_user:
        raise HTTPException(status_code=400, detail="Email already registered")

    new_user = User(
        name=admin.name,
        email=admin.email,
        password_hash=password_hash.hash(admin.password),
        role="admin",
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    return {
        "message": "Admin registered successfully",
        "user_id": new_user.id,
        **issue_token(new_user),
    }


@router.post("/admin/login")
def login_admin(user: UserLogin, db: Session = Depends(get_db)):
    existing_user = db.query(User).filter(User.email == user.email).first()
    if not existing_user or existing_user.role != "admin":
        raise HTTPException(status_code=401, detail="Invalid admin credentials")
    if not password_hash.verify(user.password, existing_user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid admin credentials")
    return issue_token(existing_user)


@router.get("/student/me")
def student_profile(student: User = Depends(require_student)):
    return {
        "user_id": student.id,
        "name": student.name,
        "email": student.email,
        "role": student.role,
    }


@router.get("/admin/me")
def admin_profile(admin: User = Depends(require_admin)):
    return {
        "user_id": admin.id,
        "name": admin.name,
        "email": admin.email,
        "role": admin.role,
    }


@router.post("/student/resume/upload")
def upload_student_resume(
    file: UploadFile = File(...),
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    if file.content_type != "application/pdf":
        raise HTTPException(status_code=400, detail="Only PDF files are allowed")

    content = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="PDF exceeds the upload size limit")
    if b"%PDF-" not in content[:1024]:
        raise HTTPException(status_code=400, detail="Uploaded file is not a valid PDF")

    UPLOAD_DIRECTORY.mkdir(parents=True, exist_ok=True)

    filename = os.path.basename((file.filename or "resume.pdf").replace("\\", "/"))
    filename = filename[:200] or "resume.pdf"
    unique_filename = f"{uuid4()}_{filename}"
    file_path = UPLOAD_DIRECTORY / unique_filename

    with open(file_path, "wb") as buffer:
        buffer.write(content)

    try:
        extracted_text = extract_text_from_pdf(str(file_path))
    except PdfReadError as exc:
        os.remove(file_path)
        raise HTTPException(status_code=400, detail="Uploaded file is not a valid PDF") from exc
    except Exception:
        os.remove(file_path)
        raise

    skills = extract_skills(extracted_text)
    resume_number = next_resume_number(student.id, db)

    resume = Resume(
        user_id=student.id,
        resume_number=resume_number,
        filename=filename,
        file_path=str(file_path),
        extracted_text=extracted_text,
        skills=json.dumps(skills),
    )
    db.add(resume)
    db.commit()
    db.refresh(resume)

    return {
        "message": "Resume uploaded successfully",
        **serialize_resume(resume),
    }


@router.get("/student/resumes")
def list_student_resumes(
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    resumes = (
        db.query(Resume)
        .filter(Resume.user_id == student.id)
        .order_by(Resume.resume_number.asc())
        .all()
    )
    return {"resumes": [serialize_resume(resume) for resume in resumes]}


@router.get("/student/jobs/search")
def search_jobs(
    q: str = Query(default="", max_length=120),
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    del student
    jobs = search_job_records(db, query_text=q)
    return {"jobs": [serialize_job(job) for job in jobs]}


@router.get("/student/jobs/{job_id}")
def get_student_job(
    job_id: int,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    del student
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return serialize_job(job)


@router.post("/student/resume/{resume_id}/auto-match")
def auto_match_resume(
    resume_id: int,
    limit: int = Query(default=10, ge=1, le=50),
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    resume = get_student_resume(resume_id, student, db)
    return run_auto_match(resume, student.id, db, limit)


@router.get("/student/resume/{resume_id}/recommendations")
def recommend_jobs_for_resume(
    resume_id: int,
    limit: int = Query(default=5, ge=1, le=20),
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    resume = get_student_resume(resume_id, student, db)
    auto_result = run_auto_match(resume, student.id, db, limit)
    return {
        "resume_id": auto_result["resume_id"],
        "resume_number": auto_result["resume_number"],
        "recommendations": auto_result["matches"],
    }


@router.get("/student/matches")
def list_student_matches(
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    matches = (
        db.query(MatchResult)
        .options(joinedload(MatchResult.job), joinedload(MatchResult.resume))
        .filter(MatchResult.user_id == student.id)
        .order_by(MatchResult.final_match.desc(), MatchResult.updated_at.desc())
        .all()
    )
    return {
        "matches": [serialize_match_record(match) for match in matches],
    }


@router.get("/student/match/{resume_id}/{job_id}")
def get_student_match_detail(
    resume_id: int,
    job_id: int,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    resume = get_student_resume(resume_id, student, db)
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    result = build_match_result(resume, job)
    saved = save_match_result(student.id, result, db)
    return {**result, "match_id": saved.id}


@router.post("/admin/jobs")
def admin_create_job(
    job_data: JobCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    del admin
    title = job_data.title.strip()
    description = job_data.description.strip()
    if not title or not description:
        raise HTTPException(status_code=422, detail="Job fields cannot be empty")

    skills = extract_skills(description)
    job = Job(
        title=title,
        description=description,
        required_skills=json.dumps(skills),
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    return {
        "message": "Job uploaded successfully",
        **serialize_job(job),
    }


@router.get("/admin/jobs")
def admin_list_jobs(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    del admin
    jobs = db.query(Job).order_by(Job.created_at.desc()).all()
    return {"jobs": [serialize_job(job) for job in jobs]}


@router.get("/admin/students")
def admin_list_students(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    del admin
    students = db.query(User).filter(User.role == "student").order_by(User.id.desc()).all()
    payload = []
    for student in students:
        resumes = (
            db.query(Resume)
            .filter(Resume.user_id == student.id)
            .order_by(Resume.resume_number.asc())
            .all()
        )
        payload.append(
            {
                "user_id": student.id,
                "name": student.name,
                "email": student.email,
                "resumes": [serialize_resume(resume) for resume in resumes],
            }
        )
    return {"students": payload}


@router.get("/admin/jobs/{job_id}")
def admin_get_job(
    job_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    del admin
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return serialize_job(job)


@router.put("/admin/jobs/{job_id}")
def admin_update_job(
    job_id: int,
    job_data: JobUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    del admin
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    updates = job_data.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=400, detail="No job fields provided")
    if any(value is None or not value.strip() for value in updates.values()):
        raise HTTPException(status_code=422, detail="Job fields cannot be empty")

    for field, value in updates.items():
        setattr(job, field, value.strip())
    if "description" in updates:
        job.required_skills = json.dumps(extract_skills(job.description))

    db.commit()
    db.refresh(job)
    return serialize_job(job)


@router.delete("/admin/jobs/{job_id}", status_code=204)
def admin_delete_job(
    job_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    del admin
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if db.query(MatchResult).filter(MatchResult.job_id == job_id).first():
        raise HTTPException(
            status_code=409,
            detail="Cannot delete a job with saved match results",
        )

    db.delete(job)
    db.commit()


@router.post("/register")
def register_user(user: UserCreate, db: Session = Depends(get_db)):
    return register_student(user, db)


@router.post("/login")
def login_user(user: UserLogin, db: Session = Depends(get_db)):
    return login_student(user, db)


@router.post("/resume/upload")
def upload_resume(
    file: UploadFile = File(...),
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    return upload_student_resume(file, student, db)


@router.post("/jobs")
def create_job(
    job_data: JobCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return admin_create_job(job_data, admin, db)


@router.get("/jobs/{job_id}")
def get_job(
    job_id: int,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    return get_student_job(job_id, student, db)


@router.get("/match/{resume_id}/{job_id}")
def match_resume_with_job(
    resume_id: int,
    job_id: int,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    return get_student_match_detail(resume_id, job_id, student, db)
