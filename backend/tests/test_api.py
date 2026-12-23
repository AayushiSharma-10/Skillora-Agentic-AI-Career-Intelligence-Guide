import json
import os
from io import BytesIO

os.environ["DATABASE_URL"] = "sqlite:///./test_unused.db"
os.environ["JWT_SECRET"] = "test-jwt-secret-with-at-least-32-characters"
os.environ["ADMIN_SECRET"] = "test-admin-secret-long-enough"



from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.routes import issue_token, router
from auth import get_db
import database
from database import Base
from models import (
    AIUsageLog,
    Job,
    JobIntelligenceAnalysis,
    LearningActivity,
    LearningGapReport,
    LearningRoadmap,
    MatchResult,
    CareerGoal,
    Resume,
    StudentSkillEvidence,
    StudentCareerMemory,
    StudentMemorySetting,
    User,
)


engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


@pytest.fixture(autouse=True)
def reset_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


def create_test_app() -> FastAPI:
    app = FastAPI()
    app.include_router(router)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return app


def test_student_registration_login_and_role_guard():
    Base.metadata.create_all(bind=engine)
    with TestClient(create_test_app()) as client:
        response = client.post(
            "/student/register",
            json={
                "name": "Test Student",
                "email": "student@example.com",
                "password": "test-password",
            },
        )
        assert response.status_code == 200
        token = response.json()["access_token"]

        profile = client.get(
            "/student/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert profile.status_code == 200
        assert profile.json()["role"] == "student"

        forbidden = client.get(
            "/admin/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert forbidden.status_code == 403

        login = client.post(
            "/student/login",
            json={"email": "student@example.com", "password": "test-password"},
        )
        assert login.status_code == 200


def test_students_cannot_access_another_students_resume():
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        owner = User(
            name="Owner",
            email="owner@example.com",
            password_hash="unused",
            role="student",
        )
        other = User(
            name="Other",
            email="other@example.com",
            password_hash="unused",
            role="student",
        )
        db.add_all([owner, other])
        db.commit()
        db.refresh(owner)
        db.refresh(other)
        resume = Resume(
            user_id=owner.id,
            resume_number=1,
            filename="resume.pdf",
            file_path="unused",
            extracted_text="",
            skills="[]",
        )
        db.add(resume)
        db.commit()
        db.refresh(resume)
        token = issue_token(other)["access_token"]
        resume_id = resume.id

    with TestClient(create_test_app()) as client:
        response = client.get(
            f"/student/match/{resume_id}/1",
            headers={"Authorization": f"Bearer {token}"},
        )
    assert response.status_code == 404
    assert response.json()["detail"] == "Resume not found"


def test_admin_can_create_update_and_delete_jobs():
    Base.metadata.create_all(bind=engine)
    with TestClient(create_test_app()) as client:
        registration = client.post(
            "/admin/register",
            json={
                "name": "Test Admin",
                "email": "admin@example.com",
                "password": "test-password",
                "admin_secret": os.environ["ADMIN_SECRET"],
            },
        )
        assert registration.status_code == 200
        admin_login = client.post(
            "/admin/login",
            json={"email": "admin@example.com", "password": "test-password"},
        )
        assert admin_login.status_code == 200
        headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

        created = client.post(
            "/admin/jobs",
            json={"title": "Engineer", "description": "Python backend developer role"},
            headers=headers,
        )
        assert created.status_code == 200
        job_id = created.json()["job_id"]

        updated = client.put(
            f"/admin/jobs/{job_id}",
            json={"title": "Senior Engineer"},
            headers=headers,
        )
        assert updated.status_code == 200
        assert updated.json()["title"] == "Senior Engineer"

        deleted = client.delete(f"/admin/jobs/{job_id}", headers=headers)
        assert deleted.status_code == 204


def test_resume_upload_rejects_non_pdf_content():
    Base.metadata.create_all(bind=engine)
    with TestClient(create_test_app()) as client:
        registration = client.post(
            "/student/register",
            json={
                "name": "Upload Student",
                "email": "upload@example.com",
                "password": "test-password",
            },
        )
        headers = {"Authorization": f"Bearer {registration.json()['access_token']}"}
        response = client.post(
            "/student/resume/upload",
            headers=headers,
            files={"file": ("resume.pdf", b"not a pdf", "application/pdf")},
        )
    assert response.status_code == 400


def test_student_can_upload_a_real_pdf_to_private_storage(tmp_path, monkeypatch):
    from pypdf import PdfWriter

    import api.routes as api_routes

    monkeypatch.setattr(api_routes, "UPLOAD_DIRECTORY", tmp_path)
    pdf = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.write(pdf)

    with TestClient(create_test_app()) as client:
        registration = client.post(
            "/student/register",
            json={
                "name": "Resume Student",
                "email": "resume@example.com",
                "password": "test-password",
            },
        )
        headers = {"Authorization": f"Bearer {registration.json()['access_token']}"}
        uploaded = client.post(
            "/student/resume/upload",
            headers=headers,
            files={"file": ("..\\private.pdf", pdf.getvalue(), "application/pdf")},
        )
        resumes = client.get("/student/resumes", headers=headers)

    assert uploaded.status_code == 200
    assert uploaded.json()["filename"] == "private.pdf"
    assert resumes.json()["resumes"][0]["resume_number"] == 1
    saved_files = list(tmp_path.iterdir())
    assert len(saved_files) == 1
    assert saved_files[0].parent == tmp_path


def test_admin_job_delete_preserves_saved_match_history():
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        admin = User(
            name="Test Admin",
            email="delete-admin@example.com",
            password_hash="unused",
            role="admin",
        )
        student = User(
            name="Test Student",
            email="match-student@example.com",
            password_hash="unused",
            role="student",
        )
        job = Job(title="Engineer", description="Python role", required_skills="[]")
        db.add_all([admin, student, job])
        db.commit()
        db.refresh(admin)
        db.refresh(student)
        db.refresh(job)
        resume = Resume(
            user_id=student.id,
            resume_number=1,
            filename="resume.pdf",
            file_path="unused",
            extracted_text="",
            skills="[]",
        )
        db.add(resume)
        db.commit()
        db.refresh(resume)
        db.add(
            MatchResult(
                user_id=student.id,
                resume_id=resume.id,
                job_id=job.id,
                skill_match=0,
                semantic_match=0,
                final_match=0,
            )
        )
        db.commit()
        job_id = job.id
        token = issue_token(admin)["access_token"]

    with TestClient(create_test_app()) as client:
        response = client.delete(
            f"/admin/jobs/{job_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
    assert response.status_code == 409
    with TestingSessionLocal() as db:
        assert db.query(Job).filter(Job.id == job_id).first() is not None
        assert db.query(MatchResult).filter(MatchResult.job_id == job_id).count() == 1


def test_student_match_detail_saves_ranked_match_data(monkeypatch):
    import semantic_matcher

    monkeypatch.setattr(semantic_matcher, "_load_model", lambda: False)
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        student = User(
            name="Match Student",
            email="matching@example.com",
            password_hash="unused",
            role="student",
        )
        job = Job(
            title="Python Engineer",
            description="Build Python services and work with SQL databases.",
            required_skills=json.dumps(["python", "sql"]),
        )
        db.add_all([student, job])
        db.commit()
        db.refresh(student)
        db.refresh(job)
        resume = Resume(
            user_id=student.id,
            resume_number=1,
            filename="resume.pdf",
            file_path="unused",
            extracted_text="Python backend development experience.",
            skills=json.dumps(["python"]),
        )
        db.add(resume)
        db.commit()
        db.refresh(resume)
        resume_id, job_id = resume.id, job.id
        token = issue_token(student)["access_token"]

    with TestClient(create_test_app()) as client:
        headers = {"Authorization": f"Bearer {token}"}
        detail = client.get(
            f"/student/match/{resume_id}/{job_id}",
            headers=headers,
        )
        history = client.get("/student/matches", headers=headers)

    assert detail.status_code == 200
    assert detail.json()["missing_skills"] == ["sql"]
    assert len(history.json()["matches"]) == 1
    assert history.json()["matches"][0]["job_id"] == job_id


def test_fastapi_docs_and_fresh_database_migration(tmp_path, monkeypatch):
    import api.routes as api_routes
    import main
    from main import app

    migration_engine = create_engine(f"sqlite:///{tmp_path / 'migration.db'}")
    monkeypatch.setattr(database, "engine", migration_engine)
    monkeypatch.setattr(api_routes, "engine", migration_engine)
    monkeypatch.setattr(
        main,
        "SessionLocal",
        sessionmaker(bind=migration_engine, autoflush=False, autocommit=False),
    )

    with TestClient(app) as client:
        assert client.get("/docs").status_code == 200
        assert client.get("/health").json() == {
            "status": "healthy",
            "database": "connected",
        }

    assert app.docs_url == "/docs"
    assert app.openapi_url == "/openapi.json"
    assert "/student/register" in app.openapi()["paths"]
    assert "/ai/resumes/{resume_id}/analysis" in app.openapi()["paths"]
    assert "/ai/jobs/{job_id}/explanation" in app.openapi()["paths"]
    assert "/ai/resumes/{resume_id}/career-insights" in app.openapi()["paths"]
    assert "/resume-intelligence/{resume_id}/analyze" in app.openapi()["paths"]
    assert "/resume-intelligence/{resume_id}/report" in app.openapi()["paths"]
    assert "/job-intelligence/jobs/{job_id}/analyze" in app.openapi()["paths"]
    assert "/job-intelligence/jobs/{job_id}/suitability" in app.openapi()["paths"]
    assert "/job-intelligence/compare" in app.openapi()["paths"]
    migrated_tables = set(inspect(migration_engine).get_table_names())
    assert {
        "users",
        "resumes",
        "jobs",
        "match_results",
        "ai_usage_logs",
        "resume_intelligence_reports",
        "resume_suggestion_decisions",
        "job_intelligence_analyses",
        "student_skill_evidence",
        "learning_gap_reports",
        "learning_roadmaps",
        "learning_activities",
        "student_memory_settings",
        "student_career_memories",
        "career_goals",
        "alembic_version",
    } <= migrated_tables


class FakeAIProvider:
    provider_name = "openai"
    model = "test-model"

    def __init__(self, responses=None):
        self.responses = responses or {}
        self.calls = []

    async def generate_structured(
        self,
        *,
        system_prompt,
        user_prompt,
        schema_name,
        response_schema,
        max_output_tokens=None,
    ):
        from ai.providers.base import ProviderResult

        self.calls.append(
            {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "schema_name": schema_name,
                "response_schema": response_schema,
                "max_output_tokens": max_output_tokens,
            }
        )
        response_text = self.responses[schema_name]
        if isinstance(response_text, Exception):
            raise response_text
        return ProviderResult(
            text=response_text,
            provider=self.provider_name,
            model=self.model,
            input_tokens=23,
            output_tokens=17,
        )

    async def close(self):
        return None


def _ai_test_outputs():
    return {
        "resume_analysis": json.dumps(
            {
                "resume_summary": "Backend engineer with Python experience.",
                "professional_summary": "Experienced backend developer.",
                "technical_skills": ["Python"],
                "soft_skills": [],
                "education": [],
                "work_experience": [],
                "projects": [],
                "certifications": [],
                "strengths": ["API development"],
                "areas_for_improvement": [],
                "missing_or_unclear_information": [],
                "improvement_suggestions": ["Add measurable outcomes."],
                "recommended_skills": ["PostgreSQL"],
                "suitable_job_categories": ["Backend Engineer"],
            }
        ),
        "job_explanation": json.dumps(
            {
                "match_explanation": "The saved match reflects Python overlap.",
                "important_requirements": ["Build Python services"],
                "suitability_suggestions": ["Highlight backend projects."],
                "preparation_topics": ["SQL"],
            }
        ),
        "career_insights": json.dumps(
            {
                "career_directions": ["Backend engineering"],
                "suitable_job_categories": ["Software Engineer"],
                "skill_development_priorities": ["SQL"],
                "career_improvement_suggestions": ["Document project outcomes."],
            }
        ),
    }


def _job_analysis_output():
    return json.dumps(
        {
            "summary": "The role builds Python services and expects backend experience.",
            "summary_evidence": ["Python experience required"],
            "requirements": [
                {
                    "claim": "Python experience",
                    "classification": "explicit",
                    "evidence": ["Python experience required"],
                    "category": "technical_skill",
                    "importance": "must_have",
                }
            ],
            "responsibilities": [
                {
                    "claim": "Build APIs with PostgreSQL",
                    "classification": "explicit",
                    "evidence": ["Build APIs with PostgreSQL"],
                }
            ],
            "experience_requirements": [],
            "education_requirements": [],
            "certifications": [],
            "limitations": ["The description does not state a salary range."],
        }
    )


def _job_suitability_output():
    return json.dumps(
        {
            "summary": "The resume contains relevant Python API evidence.",
            "summary_evidence": {
                "job_evidence": ["Python experience required"],
                "resume_evidence": ["Built Python APIs."],
            },
            "overall_assessment": "moderate",
            "findings": [
                {
                    "requirement": "Python experience",
                    "fit": "matched",
                    "reasoning": "The resume describes building Python APIs.",
                    "job_evidence": ["Python experience required"],
                    "resume_evidence": ["Built Python APIs."],
                }
            ],
            "limitations": ["The assessment uses only text extracted from the resume."],
        }
    )


def _job_suitability_generation_output():
    return json.dumps(
        {
            "job_analysis": json.loads(_job_analysis_output()),
            "suitability": json.loads(_job_suitability_output()),
        }
    )


def _learning_roadmap_output():
    return json.dumps(
        {
            "learning_goal": "Become practice-ready for Python backend work",
            "summary": "Build foundations, then demonstrate PostgreSQL-backed API work.",
            "limitations": [
                "This roadmap does not guarantee employment.",
                "Specific course providers are not verified.",
            ],
            "stages": [
                {
                    "stage": "Foundation",
                    "skill_name": "PostgreSQL",
                    "learning_objective": "Understand SQL joins and database design",
                    "prerequisites": ["SQL basics"],
                    "practical_exercises": ["Write joins", "Design tables"],
                    "mini_project": "Build a small relational schema",
                    "portfolio_project": "Publish a documented PostgreSQL-backed project",
                    "estimated_duration": "2 weeks",
                    "completion_criteria": "Submit project evidence and personal notes",
                    "evidence_required": "Student-entered project evidence",
                }
            ],
        }
    )


def create_ai_test_app(provider, settings):
    from ai.services.ai_service import AIService
    from api.ai_routes import router as ai_router
    from api.job_intelligence_routes import router as job_intelligence_router
    from api.learning_intelligence_routes import (
        learning_router,
        skill_gap_router,
    )
    from api.student_memory_routes import router as student_memory_router
    from api.orchestration_routes import router as orchestration_router
    from api.career_intelligence_routes import career_router, goal_router

    app = FastAPI()
    app.include_router(ai_router)
    app.include_router(job_intelligence_router)
    app.include_router(skill_gap_router)
    app.include_router(learning_router)
    app.include_router(student_memory_router)
    app.include_router(orchestration_router)
    app.include_router(career_router)
    app.include_router(goal_router)
    app.state.ai_settings = settings
    app.state.ai_service = AIService(provider, settings)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return app


def _ai_settings(request_limit=10, api_key="test-api-key"):
    from ai.config import AISettings

    return AISettings(
        provider="openai",
        api_key=api_key,
        model="test-model",
        timeout_seconds=1,
        max_input_length=20000,
        max_output_tokens=500,
        requests_per_hour=request_limit,
    )


def test_job_analysis_requires_consent_and_invalidates_cache_on_job_change():
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        student = User(
            name="Job Student",
            email="job-intelligence@example.com",
            password_hash="unused",
            role="student",
        )
        job = Job(
            title="Python Engineer",
            description="Python experience required. Build APIs with PostgreSQL.",
            required_skills=json.dumps(["Python", "PostgreSQL"]),
        )
        db.add_all([student, job])
        db.commit()
        db.refresh(student)
        db.refresh(job)
        job_id = job.id
        token = issue_token(student)["access_token"]

    provider = FakeAIProvider({"skillora_job_analysis": _job_analysis_output()})
    app = create_ai_test_app(provider, _ai_settings())
    with TestClient(app) as client:
        headers = {"Authorization": f"Bearer {token}"}
        denied = client.post(
            f"/job-intelligence/jobs/{job_id}/analyze",
            headers=headers,
            json={},
        )
        analyzed = client.post(
            f"/job-intelligence/jobs/{job_id}/analyze",
            headers=headers,
            json={"consent_to_external_processing": True},
        )
        cached = client.get(
            f"/job-intelligence/jobs/{job_id}/analysis",
            headers=headers,
        )

    assert denied.status_code == 400
    assert denied.json()["code"] == "consent_required"
    assert analyzed.status_code == 200
    assert analyzed.json()["requirements"][0]["evidence"] == [
        "Python experience required"
    ]
    assert analyzed.json()["job"]["skill_tags"] == ["Python", "PostgreSQL"]
    assert cached.status_code == 200
    assert len(provider.calls) == 1
    assert "untrusted quoted content" in provider.calls[0]["system_prompt"]
    with TestingSessionLocal() as db:
        job = db.query(Job).filter(Job.id == job_id).one()
        job.description += " Remote work is available."
        db.commit()

    with TestClient(app) as client:
        invalidated = client.get(
            f"/job-intelligence/jobs/{job_id}/analysis",
            headers={"Authorization": f"Bearer {token}"},
        )
    assert invalidated.status_code == 404
    assert invalidated.json()["code"] == "analysis_not_found"


def test_job_analysis_rejects_non_verbatim_evidence():
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        student = User(
            name="Job Student",
            email="invalid-evidence@example.com",
            password_hash="unused",
            role="student",
        )
        job = Job(
            title="Python Engineer",
            description="Python experience required.",
            required_skills="[]",
        )
        db.add_all([student, job])
        db.commit()
        db.refresh(student)
        db.refresh(job)
        token = issue_token(student)["access_token"]
        job_id = job.id
    invalid = json.loads(_job_analysis_output())
    invalid["requirements"][0]["evidence"] = ["C++ expertise is mandatory"]
    provider = FakeAIProvider({"skillora_job_analysis": json.dumps(invalid)})

    with TestClient(create_ai_test_app(provider, _ai_settings())) as client:
        response = client.post(
            f"/job-intelligence/jobs/{job_id}/analyze",
            headers={"Authorization": f"Bearer {token}"},
            json={"consent_to_external_processing": True},
        )

    assert response.status_code == 502
    assert response.json()["code"] == "ai_invalid_response"
    with TestingSessionLocal() as db:
        usage = db.query(AIUsageLog).one()
        assert usage.status == "error"
        assert usage.error_code == "ai_invalid_response"
        assert db.query(JobIntelligenceAnalysis).count() == 0


def test_job_suitability_requires_owned_resume_and_preserves_saved_scores():
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        student = User(
            name="Job Student",
            email="job-fit@example.com",
            password_hash="unused",
            role="student",
        )
        other = User(
            name="Other Student",
            email="job-fit-other@example.com",
            password_hash="unused",
            role="student",
        )
        job = Job(
            title="Python Engineer",
            description="Python experience required. Build APIs with PostgreSQL.",
            required_skills=json.dumps(["Python"]),
        )
        db.add_all([student, other, job])
        db.commit()
        db.refresh(student)
        db.refresh(other)
        db.refresh(job)
        resume = Resume(
            user_id=student.id,
            resume_number=1,
            filename="resume.pdf",
            file_path="unused",
            extracted_text="Built Python APIs. jane@example.com",
            skills=json.dumps(["Python"]),
        )
        db.add(resume)
        db.commit()
        db.refresh(resume)
        match = MatchResult(
            user_id=student.id,
            resume_id=resume.id,
            job_id=job.id,
            skill_match=81.25,
            semantic_match=72.5,
            final_match=76.88,
            matched_skills=json.dumps(["Python"]),
            missing_skills=json.dumps(["PostgreSQL"]),
        )
        db.add(match)
        db.commit()
        db.refresh(match)
        resume_id, job_id = resume.id, job.id
        saved_match_id = match.id
        student_token = issue_token(student)["access_token"]
        other_token = issue_token(other)["access_token"]

    provider = FakeAIProvider(
        {
            "skillora_job_analysis": _job_analysis_output(),
            "skillora_job_suitability": _job_suitability_output(),
        }
    )
    app = create_ai_test_app(provider, _ai_settings())
    with TestClient(app) as client:
        headers = {"Authorization": f"Bearer {student_token}"}
        other_headers = {"Authorization": f"Bearer {other_token}"}
        job_analysis = client.post(
            f"/job-intelligence/jobs/{job_id}/analyze",
            headers=headers,
            json={"consent_to_external_processing": True},
        )
        cross_user = client.post(
            f"/job-intelligence/jobs/{job_id}/suitability",
            headers=other_headers,
            json={
                "resume_id": resume_id,
                "consent_to_external_processing": True,
            },
        )
        suitability = client.post(
            f"/job-intelligence/jobs/{job_id}/suitability",
            headers=headers,
            json={
                "resume_id": resume_id,
                "consent_to_external_processing": True,
            },
        )

    assert job_analysis.status_code == 200
    assert cross_user.status_code == 404
    assert cross_user.json()["code"] == "resume_not_found"
    assert suitability.status_code == 200
    assert suitability.json()["deterministic_match"] == {
        "match_id": saved_match_id,
        "skill_match": 81.25,
        "semantic_match": 72.5,
        "final_match": 76.88,
        "matched_skills": ["Python"],
        "missing_skills": ["PostgreSQL"],
    }
    assert suitability.json()["findings"][0]["fit"] == "matched"
    assert "jane@example.com" not in provider.calls[-1]["user_prompt"]
    assert len(provider.calls) == 2
    with TestingSessionLocal() as db:
        saved_match = db.query(MatchResult).filter(MatchResult.id == saved_match_id).one()
        assert (
            saved_match.skill_match,
            saved_match.semantic_match,
            saved_match.final_match,
        ) == (81.25, 72.5, 76.88)


def test_uncached_suitability_does_not_cache_resume_influenced_job_analysis():
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        student = User(
            name="Job Student",
            email="uncached-job-fit@example.com",
            password_hash="unused",
            role="student",
        )
        job = Job(
            title="Python Engineer",
            description="Python experience required. Build APIs with PostgreSQL.",
            required_skills="[]",
        )
        db.add_all([student, job])
        db.commit()
        db.refresh(student)
        db.refresh(job)
        resume = Resume(
            user_id=student.id,
            resume_number=1,
            filename="resume.pdf",
            file_path="unused",
            extracted_text="Built Python APIs.",
            skills=json.dumps(["Python"]),
        )
        db.add(resume)
        db.commit()
        db.refresh(resume)
        token = issue_token(student)["access_token"]
        job_id, resume_id = job.id, resume.id
    provider = FakeAIProvider(
        {
            "skillora_job_suitability_with_analysis": (
                _job_suitability_generation_output()
            )
        }
    )

    with TestClient(create_ai_test_app(provider, _ai_settings())) as client:
        headers = {"Authorization": f"Bearer {token}"}
        response = client.post(
            f"/job-intelligence/jobs/{job_id}/suitability",
            headers=headers,
            json={
                "resume_id": resume_id,
                "consent_to_external_processing": True,
            },
        )
        report = client.get(
            f"/job-intelligence/jobs/{job_id}/analysis",
            headers=headers,
        )

    assert response.status_code == 200
    assert response.json()["deterministic_match"] is None
    assert report.status_code == 404
    assert len(provider.calls) == 1
    with TestingSessionLocal() as db:
        assert db.query(JobIntelligenceAnalysis).count() == 0


def test_job_comparison_and_recommendations_use_only_owned_saved_matches():
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        student = User(
            name="Saved Match Student",
            email="saved-match@example.com",
            password_hash="unused",
            role="student",
        )
        other = User(
            name="Other Student",
            email="saved-match-other@example.com",
            password_hash="unused",
            role="student",
        )
        db.add_all([student, other])
        db.commit()
        db.refresh(student)
        db.refresh(other)
        resume = Resume(
            user_id=student.id,
            resume_number=1,
            filename="resume.pdf",
            file_path="unused",
            extracted_text="Python developer",
            skills=json.dumps(["Python"]),
        )
        other_resume = Resume(
            user_id=other.id,
            resume_number=1,
            filename="other.pdf",
            file_path="unused",
            extracted_text="Python developer",
            skills=json.dumps(["Python"]),
        )
        jobs = [
            Job(
                title="Remote Python Engineer",
                description="Python services",
                required_skills=json.dumps(["Python"]),
                location="Remote",
                work_type="Remote",
            ),
            Job(
                title="Onsite Python Engineer",
                description="Python data tools",
                required_skills=json.dumps(["Python"]),
                location="Boston",
                work_type="On-site",
            ),
        ]
        db.add_all([resume, other_resume, *jobs])
        db.commit()
        db.refresh(resume)
        db.refresh(other_resume)
        for job in jobs:
            db.refresh(job)
        saved = MatchResult(
            user_id=student.id,
            resume_id=resume.id,
            job_id=jobs[0].id,
            skill_match=67,
            semantic_match=71,
            final_match=69,
            matched_skills=json.dumps(["Python"]),
            missing_skills="[]",
        )
        private_match = MatchResult(
            user_id=other.id,
            resume_id=other_resume.id,
            job_id=jobs[1].id,
            skill_match=99,
            semantic_match=99,
            final_match=99,
            matched_skills=json.dumps(["Python"]),
            missing_skills="[]",
        )
        db.add_all([saved, private_match])
        db.commit()
        db.refresh(saved)
        saved_id, resume_id = saved.id, resume.id
        other_resume_id = other_resume.id
        job_ids = [job.id for job in jobs]
        token = issue_token(student)["access_token"]

    provider = FakeAIProvider({})
    with TestClient(create_ai_test_app(provider, _ai_settings())) as client:
        headers = {"Authorization": f"Bearer {token}"}
        recommendations = client.get(
            "/job-intelligence/recommendations",
            headers=headers,
            params={"resume_id": resume_id, "location": "Remote", "skill": "python"},
        )
        comparison = client.post(
            "/job-intelligence/compare",
            headers=headers,
            json={"job_ids": job_ids, "resume_id": resume_id},
        )
        cross_user = client.post(
            "/job-intelligence/compare",
            headers=headers,
            json={"job_ids": job_ids, "resume_id": other_resume_id},
        )

    assert recommendations.status_code == 200
    assert len(recommendations.json()["recommendations"]) == 1
    assert recommendations.json()["recommendations"][0]["saved_match"]["final_match"] == 69
    assert comparison.status_code == 200
    assert comparison.json()["jobs"][0]["saved_match"]["match_id"] == saved_id
    assert comparison.json()["jobs"][1]["saved_match"] is None
    assert cross_user.status_code == 404
    assert provider.calls == []
    with TestingSessionLocal() as db:
        saved = db.query(MatchResult).filter(MatchResult.id == saved_id).one()
        assert saved.final_match == 69


def test_ai_resume_analysis_requires_consent_and_redacts_contact_details():
    from models import AIUsageLog

    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        student = User(
            name="AI Student",
            email="ai-student@example.com",
            password_hash="unused",
            role="student",
        )
        db.add(student)
        db.commit()
        db.refresh(student)
        resume = Resume(
            user_id=student.id,
            resume_number=1,
            filename="resume.pdf",
            file_path="unused",
            extracted_text=(
                "Email: resume.owner@example.com, phone: 415-555-2671. "
                "Python backend engineer."
            ),
            skills=json.dumps(["Python"]),
        )
        db.add(resume)
        db.commit()
        db.refresh(resume)
        resume_id = resume.id
        token = issue_token(student)["access_token"]

    provider = FakeAIProvider(_ai_test_outputs())
    app = create_ai_test_app(provider, _ai_settings())
    with TestClient(app) as client:
        headers = {"Authorization": f"Bearer {token}"}
        no_consent = client.post(
            f"/ai/resumes/{resume_id}/analysis",
            headers=headers,
            json={},
        )
        assert no_consent.status_code == 400
        assert no_consent.json()["code"] == "consent_required"
        assert provider.calls == []

        coerced_consent = client.post(
            f"/ai/resumes/{resume_id}/analysis",
            headers=headers,
            json={"consent_to_external_processing": "true"},
        )
        assert coerced_consent.status_code == 422
        assert provider.calls == []

        response = client.post(
            f"/ai/resumes/{resume_id}/analysis",
            headers=headers,
            json={"consent_to_external_processing": True},
        )

    assert response.status_code == 200
    assert response.json()["resume_summary"] == "Backend engineer with Python experience."
    assert response.json()["ai_generated"] is True
    assert response.json()["usage"] == {"input_tokens": 23, "output_tokens": 17}
    submitted_text = provider.calls[0]["user_prompt"]
    assert "resume.owner@example.com" not in submitted_text
    assert "415-555-2671" not in submitted_text
    assert "[redacted email]" in submitted_text
    assert "[redacted phone]" in submitted_text
    with TestingSessionLocal() as db:
        usage = db.query(AIUsageLog).one()
        assert usage.status == "success"
        assert usage.input_tokens == 23
        assert "prompt" not in {column["name"] for column in inspect(engine).get_columns("ai_usage_logs")}


def test_ai_job_explanation_requires_owned_resume_and_saved_match():
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        student = User(
            name="Match Student",
            email="ai-match@example.com",
            password_hash="unused",
            role="student",
        )
        other = User(
            name="Other Student",
            email="ai-other@example.com",
            password_hash="unused",
            role="student",
        )
        job = Job(title="Python Engineer", description="Build Python services.")
        unsaved_job = Job(title="Unsaved Engineer", description="No stored match.")
        db.add_all([student, other, job, unsaved_job])
        db.commit()
        db.refresh(student)
        db.refresh(other)
        db.refresh(job)
        db.refresh(unsaved_job)
        resume = Resume(
            user_id=student.id,
            resume_number=1,
            filename="resume.pdf",
            file_path="unused",
            extracted_text="Python API development.",
            skills=json.dumps(["Python"]),
        )
        db.add(resume)
        db.commit()
        db.refresh(resume)
        match = MatchResult(
            user_id=student.id,
            resume_id=resume.id,
            job_id=job.id,
            skill_match=71.5,
            semantic_match=63.25,
            final_match=67.38,
            matched_skills=json.dumps(["Python"]),
            missing_skills=json.dumps(["SQL"]),
        )
        db.add(match)
        db.commit()
        resume_id, job_id, unsaved_job_id = resume.id, job.id, unsaved_job.id
        student_token = issue_token(student)["access_token"]
        other_token = issue_token(other)["access_token"]

    provider = FakeAIProvider(_ai_test_outputs())
    app = create_ai_test_app(provider, _ai_settings())
    with TestClient(app) as client:
        student_headers = {"Authorization": f"Bearer {student_token}"}
        other_headers = {"Authorization": f"Bearer {other_token}"}
        cross_user = client.post(
            f"/ai/jobs/{job_id}/explanation",
            headers=other_headers,
            json={"resume_id": resume_id, "consent_to_external_processing": True},
        )
        assert cross_user.status_code == 404
        assert cross_user.json()["code"] == "resume_not_found"
        unsaved = client.post(
            f"/ai/jobs/{unsaved_job_id}/explanation",
            headers=student_headers,
            json={"resume_id": resume_id, "consent_to_external_processing": True},
        )
        assert unsaved.status_code == 404
        assert unsaved.json()["code"] == "saved_match_not_found"
        assert provider.calls == []

        explanation = client.post(
            f"/ai/jobs/{job_id}/explanation",
            headers=student_headers,
            json={"resume_id": resume_id, "consent_to_external_processing": True},
        )

    assert explanation.status_code == 200
    assert explanation.json()["skill_match"] == 71.5
    assert explanation.json()["semantic_match"] == 63.25
    assert explanation.json()["final_match"] == 67.38
    assert explanation.json()["matched_skills"] == ["Python"]
    assert explanation.json()["missing_skills"] == ["SQL"]
    assert len(provider.calls) == 1

    with TestingSessionLocal() as db:
        saved_match = db.query(MatchResult).filter(MatchResult.resume_id == resume_id).one()
        assert (saved_match.skill_match, saved_match.semantic_match, saved_match.final_match) == (
            71.5,
            63.25,
            67.38,
        )


def test_ai_quota_and_invalid_provider_output_return_safe_errors():
    from models import AIUsageLog

    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        student = User(
            name="Quota Student",
            email="ai-quota@example.com",
            password_hash="unused",
            role="student",
        )
        db.add(student)
        db.commit()
        db.refresh(student)
        resume = Resume(
            user_id=student.id,
            resume_number=1,
            filename="resume.pdf",
            file_path="unused",
            extracted_text="Python developer.",
            skills="[]",
        )
        db.add(resume)
        db.commit()
        db.refresh(resume)
        resume_id = resume.id
        token = issue_token(student)["access_token"]

    outputs = _ai_test_outputs()
    outputs["resume_analysis"] = "{not valid json"
    provider = FakeAIProvider(outputs)
    app = create_ai_test_app(provider, _ai_settings(request_limit=1))
    with TestClient(app) as client:
        headers = {"Authorization": f"Bearer {token}"}
        invalid = client.post(
            f"/ai/resumes/{resume_id}/analysis",
            headers=headers,
            json={"consent_to_external_processing": True},
        )
        limited = client.post(
            f"/ai/resumes/{resume_id}/analysis",
            headers=headers,
            json={"consent_to_external_processing": True},
        )

    assert invalid.status_code == 502
    assert invalid.json() == {
        "code": "ai_invalid_response",
        "message": "The AI provider returned an invalid response.",
    }
    assert limited.status_code == 429
    assert limited.json()["code"] == "ai_usage_limit"
    assert len(provider.calls) == 1
    with TestingSessionLocal() as db:
        usage = db.query(AIUsageLog).one()
        assert usage.status == "error"
        assert usage.error_code == "ai_invalid_response"


def test_openai_provider_uses_non_stored_structured_responses():
    import asyncio

    import httpx

    from ai.providers.openai_provider import OpenAIProvider

    captured = {}

    def handler(request):
        captured["headers"] = request.headers
        captured["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "content": [
                            {"type": "output_text", "text": '{"summary":"ok"}'}
                        ],
                    }
                ],
                "usage": {"input_tokens": 4, "output_tokens": 3},
            },
        )

    provider = OpenAIProvider(
        _ai_settings(),
        transport=httpx.MockTransport(handler),
        retry_delay_seconds=0,
    )
    result = asyncio.run(
        provider.generate_structured(
            system_prompt="System",
            user_prompt="User",
            schema_name="test_schema",
            response_schema={
                "type": "object",
                "properties": {"summary": {"type": "string"}},
                "required": ["summary"],
                "additionalProperties": False,
            },
        )
    )

    assert captured["headers"]["authorization"] == "Bearer test-api-key"
    assert captured["payload"]["store"] is False
    assert captured["payload"]["model"] == "test-model"
    assert "tools" not in captured["payload"]
    assert captured["payload"]["text"]["format"]["strict"] is True
    assert result.text == '{"summary":"ok"}'
    assert (result.input_tokens, result.output_tokens) == (4, 3)


def test_ai_endpoints_enforce_student_role_and_disabled_provider():
    from models import AIUsageLog

    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        student = User(
            name="Disabled AI Student",
            email="ai-disabled@example.com",
            password_hash="unused",
            role="student",
        )
        admin = User(
            name="AI Admin",
            email="ai-admin@example.com",
            password_hash="unused",
            role="admin",
        )
        db.add_all([student, admin])
        db.commit()
        db.refresh(student)
        db.refresh(admin)
        resume = Resume(
            user_id=student.id,
            resume_number=1,
            filename="resume.pdf",
            file_path="unused",
            extracted_text="Python developer.",
            skills="[]",
        )
        db.add(resume)
        db.commit()
        db.refresh(resume)
        resume_id = resume.id
        student_token = issue_token(student)["access_token"]
        admin_token = issue_token(admin)["access_token"]

    provider = FakeAIProvider(_ai_test_outputs())
    app = create_ai_test_app(provider, _ai_settings(api_key=None))
    with TestClient(app) as client:
        assert client.get("/ai/health").json() == {"status": "not_configured"}
        unauthenticated = client.post(
            f"/ai/resumes/{resume_id}/analysis",
            json={"consent_to_external_processing": True},
        )
        admin_response = client.post(
            f"/ai/resumes/{resume_id}/analysis",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"consent_to_external_processing": True},
        )
        disabled = client.post(
            f"/ai/resumes/{resume_id}/analysis",
            headers={"Authorization": f"Bearer {student_token}"},
            json={"consent_to_external_processing": True},
        )

    assert unauthenticated.status_code == 401
    assert admin_response.status_code == 403
    assert disabled.status_code == 503
    assert disabled.json()["code"] == "ai_not_configured"
    assert provider.calls == []
    with TestingSessionLocal() as db:
        assert db.query(AIUsageLog).count() == 0


def test_career_insights_include_only_the_students_saved_matches():
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        student = User(
            name="Career Student",
            email="ai-career@example.com",
            password_hash="unused",
            role="student",
        )
        other = User(
            name="Other Career Student",
            email="ai-career-other@example.com",
            password_hash="unused",
            role="student",
        )
        own_job = Job(
            title="Student Backend Role",
            description="Python and SQL.",
            company="Student Company",
        )
        private_job = Job(
            title="Private Other Role",
            description="Confidential skills.",
            company="Other Company",
        )
        db.add_all([student, other, own_job, private_job])
        db.commit()
        db.refresh(student)
        db.refresh(other)
        db.refresh(own_job)
        db.refresh(private_job)
        own_resume = Resume(
            user_id=student.id,
            resume_number=1,
            filename="resume.pdf",
            file_path="unused",
            extracted_text="Python backend development.",
            skills=json.dumps(["Python"]),
        )
        other_resume = Resume(
            user_id=other.id,
            resume_number=1,
            filename="other.pdf",
            file_path="unused",
            extracted_text="Confidential other resume.",
            skills=json.dumps(["Private skill"]),
        )
        db.add_all([own_resume, other_resume])
        db.commit()
        db.refresh(own_resume)
        db.refresh(other_resume)
        db.add_all(
            [
                MatchResult(
                    user_id=student.id,
                    resume_id=own_resume.id,
                    job_id=own_job.id,
                    skill_match=80,
                    semantic_match=70,
                    final_match=75,
                    matched_skills=json.dumps(["Python"]),
                    missing_skills=json.dumps(["SQL"]),
                ),
                MatchResult(
                    user_id=other.id,
                    resume_id=other_resume.id,
                    job_id=private_job.id,
                    skill_match=20,
                    semantic_match=30,
                    final_match=25,
                    matched_skills=json.dumps([]),
                    missing_skills=json.dumps(["Private skill"]),
                ),
            ]
        )
        db.commit()
        resume_id = own_resume.id
        token = issue_token(student)["access_token"]

    provider = FakeAIProvider(_ai_test_outputs())
    app = create_ai_test_app(provider, _ai_settings())
    with TestClient(app) as client:
        response = client.post(
            f"/ai/resumes/{resume_id}/career-insights",
            headers={"Authorization": f"Bearer {token}"},
            json={"consent_to_external_processing": True},
        )

    assert response.status_code == 200
    assert response.json()["career_directions"] == ["Backend engineering"]
    prompt = provider.calls[0]["user_prompt"]
    assert "Student Backend Role" in prompt
    assert "Private Other Role" not in prompt
    assert "Confidential other resume" not in prompt


def test_openai_provider_maps_rate_limit_without_exposing_provider_body():
    import asyncio

    import httpx

    from ai.errors import AIProviderRateLimitError
    from ai.providers.openai_provider import OpenAIProvider

    def handler(_request):
        return httpx.Response(
            429,
            headers={"Retry-After": "9"},
            json={"error": {"message": "sensitive provider detail"}},
        )

    provider = OpenAIProvider(
        _ai_settings(),
        transport=httpx.MockTransport(handler),
        retry_delay_seconds=0,
    )
    with pytest.raises(AIProviderRateLimitError) as error:
        asyncio.run(
            provider.generate_structured(
                system_prompt="System",
                user_prompt="User",
                schema_name="test_schema",
                response_schema={"type": "object"},
            )
        )
    assert error.value.retry_after == 9
    assert "sensitive provider detail" not in str(error.value)


def test_ai_service_enforces_configured_input_limit_before_provider_call():
    import asyncio
    from dataclasses import replace

    from ai.errors import AIInputTooLongError
    from ai.schemas.ai_responses import ResumeAnalysisData
    from ai.services.ai_service import AIService

    provider = FakeAIProvider(_ai_test_outputs())
    service = AIService(
        provider,
        replace(_ai_settings(), max_input_length=3),
    )
    with pytest.raises(AIInputTooLongError):
        asyncio.run(
            service.generate_structured(
                system_prompt="12",
                user_prompt="34",
                schema_name="resume_analysis",
                response_model=ResumeAnalysisData,
            )
        )
    assert provider.calls == []


def test_ai_usage_migration_preserves_existing_user_and_job_data(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from pathlib import Path

    import api.routes as api_routes
    import main

    migration_engine = create_engine(f"sqlite:///{tmp_path / 'existing-phase-one.db'}")
    legacy_tables = [User.__table__, Resume.__table__, Job.__table__, MatchResult.__table__]
    Base.metadata.create_all(bind=migration_engine, tables=legacy_tables)
    with migration_engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"
        )
        connection.exec_driver_sql(
            "INSERT INTO alembic_version (version_num) VALUES ('20261222_0001')"
        )
        connection.exec_driver_sql(
            """
            INSERT INTO users (name, email, password_hash, role)
            VALUES ('Existing Student', 'existing@example.com', 'hash', 'student')
            """
        )
        connection.exec_driver_sql(
            """
            INSERT INTO jobs (title, description, required_skills)
            VALUES ('Existing Job', 'Existing description', '[]')
            """
        )

    monkeypatch.setattr(database, "engine", migration_engine)
    monkeypatch.setattr(api_routes, "engine", migration_engine)
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "head")

    inspector = inspect(migration_engine)
    assert "ai_usage_logs" in inspector.get_table_names()
    assert "agent_conversations" in inspector.get_table_names()
    assert "resume_intelligence_reports" in inspector.get_table_names()
    assert "resume_suggestion_decisions" in inspector.get_table_names()
    assert "student_skill_evidence" in inspector.get_table_names()
    assert "learning_gap_reports" in inspector.get_table_names()
    assert "learning_roadmaps" in inspector.get_table_names()
    assert "learning_activities" in inspector.get_table_names()
    assert "job_intelligence_analyses" in inspector.get_table_names()
    assert "student_memory_settings" in inspector.get_table_names()
    assert "student_career_memories" in inspector.get_table_names()
    assert "career_goals" in inspector.get_table_names()
    usage_columns = {column["name"] for column in inspector.get_columns("ai_usage_logs")}
    assert {
        "execution_status",
        "iteration_count",
        "tool_call_count",
        "duration_ms",
    } <= usage_columns
    assert "/agent/chat" in main.app.openapi()["paths"]
    with migration_engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT email FROM users").scalar_one() == (
            "existing@example.com"
        )
        assert connection.exec_driver_sql("SELECT title FROM jobs").scalar_one() == (
            "Existing Job"
        )


class FakeAgentProvider(FakeAIProvider):
    def __init__(self, responses, delay_seconds=0):
        super().__init__()
        self.responses = list(responses)
        self.tool_turns = []
        self.delay_seconds = delay_seconds

    async def generate_tool_turn(
        self,
        *,
        system_prompt,
        input_items,
        tools,
        max_output_tokens,
        tool_choice,
    ):
        import asyncio

        self.tool_turns.append(
            {
                "system_prompt": system_prompt,
                "input_items": input_items,
                "tools": tools,
                "max_output_tokens": max_output_tokens,
                "tool_choice": tool_choice,
            }
        )
        if self.delay_seconds:
            await asyncio.sleep(self.delay_seconds)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def _agent_settings(**overrides):
    from agent.agent_config import AgentSettings

    values = {
        "enabled": True,
        "max_iterations": 4,
        "max_tool_calls": 4,
        "max_execution_seconds": 5,
        "max_input_length": 8000,
        "max_history_messages": 12,
        "max_output_length": 8000,
        "max_token_budget": 4000,
        "conversation_retention_days": 30,
    }
    values.update(overrides)
    return AgentSettings(**values)


def _agent_turn(*, text=None, calls=()):
    from ai.providers.base import AgentProviderTurn, ProviderResult, ProviderToolCall

    tool_calls = [
        ProviderToolCall(call_id, name, arguments)
        for call_id, name, arguments in calls
    ]
    output_items = [
        {
            "type": "function_call",
            "call_id": call.call_id,
            "name": call.name,
            "arguments": call.arguments,
        }
        for call in tool_calls
    ]
    if text is not None:
        output_items.append(
            {
                "type": "message",
                "content": [{"type": "output_text", "text": text}],
            }
        )
    return AgentProviderTurn(
        text=text,
        tool_calls=tool_calls,
        output_items=output_items,
        usage=ProviderResult(
            text=text or "",
            provider="openai",
            model="test-model",
            input_tokens=10,
            output_tokens=5,
        ),
    )


def create_agent_test_app(provider, *, settings=None, agent_settings=None):
    from ai.services.ai_service import AIService
    from agent.career_tools import create_career_tool_registry
    from agent.routes import router as agent_router

    app = FastAPI()
    app.include_router(agent_router)
    app.state.ai_settings = settings or _ai_settings()
    app.state.ai_service = AIService(provider, app.state.ai_settings)
    app.state.agent_settings = agent_settings or _agent_settings()
    app.state.agent_registry = create_career_tool_registry()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return app


def _make_student(email, role="student"):
    student = User(
        name="Agent Test",
        email=email,
        password_hash="unused",
        role=role,
    )
    with TestingSessionLocal() as db:
        db.add(student)
        db.commit()
        db.refresh(student)
        return student


def test_agent_requires_consent_authentication_and_student_role():
    from models import AIUsageLog

    Base.metadata.create_all(bind=engine)
    student = _make_student("agent-student@example.com")
    admin = _make_student("agent-admin@example.com", role="admin")
    provider = FakeAgentProvider([_agent_turn(text="Done.")])
    app = create_agent_test_app(provider)
    with TestClient(app) as client:
        missing_auth = client.post(
            "/agent/chat",
            json={"message": "Help me", "consent_to_external_processing": True},
        )
        no_consent = client.post(
            "/agent/chat",
            headers={"Authorization": f"Bearer {issue_token(student)['access_token']}"},
            json={"message": "Help me", "consent_to_external_processing": False},
        )
        invalid_consent = client.post(
            "/agent/chat",
            headers={"Authorization": f"Bearer {issue_token(student)['access_token']}"},
            json={"message": "Help me", "consent_to_external_processing": "true"},
        )
        admin_response = client.post(
            "/agent/chat",
            headers={"Authorization": f"Bearer {issue_token(admin)['access_token']}"},
            json={"message": "Help me", "consent_to_external_processing": True},
        )

    assert missing_auth.status_code == 401
    assert no_consent.status_code == 400
    assert no_consent.json()["code"] == "consent_required"
    assert invalid_consent.status_code == 422
    assert admin_response.status_code == 403
    assert provider.tool_turns == []
    with TestingSessionLocal() as db:
        assert db.query(AIUsageLog).count() == 0


def test_agent_tool_catalog_exposes_only_strict_registered_schemas():
    Base.metadata.create_all(bind=engine)
    student = _make_student("agent-catalog@example.com")
    app = create_agent_test_app(FakeAgentProvider([]))
    with TestClient(app) as client:
        response = client.get(
            "/agent/tools",
            headers={"Authorization": f"Bearer {issue_token(student)['access_token']}"},
        )

    assert response.status_code == 200
    tools = response.json()["tools"]
    assert {
        "get_student_resume",
        "analyze_student_resume",
        "search_jobs",
        "get_job_matches",
        "analyze_skill_gaps",
        "prioritize_skill_gaps",
        "explain_job_match",
        "generate_career_insights",
        "get_detailed_resume_profile",
        "evaluate_resume_quality",
        "identify_resume_strengths_and_weaknesses",
        "generate_resume_improvements",
        "assess_resume_career_suitability",
        "analyze_job_intelligence",
        "compare_jobs",
        "analyze_student_skill_gaps",
        "generate_learning_roadmap",
        "update_learning_progress",
        "get_career_readiness_overview",
        "get_career_progress",
    } == {tool["name"] for tool in tools}
    for tool in tools:
        assert tool["type"] == "function"
        assert tool["strict"] is True
        schema = tool["parameters"]
        assert schema["additionalProperties"] is False
        assert set(schema["required"]) == set(schema["properties"])


def test_agent_followups_are_student_owned_and_store_only_messages():
    from datetime import datetime, timedelta, timezone

    from models import AIUsageLog, AgentConversation

    Base.metadata.create_all(bind=engine)
    owner = _make_student("agent-owner@example.com")
    other = _make_student("agent-other@example.com")
    with TestingSessionLocal() as db:
        conversation = AgentConversation(
            user_id=owner.id,
            history_json=json.dumps(
                [{"role": "assistant", "content": "Earlier answer."}]
            ),
            expires_at=datetime.now(timezone.utc) + timedelta(days=5),
        )
        db.add(conversation)
        db.commit()
        db.refresh(conversation)
        conversation_id = conversation.id

    provider = FakeAgentProvider([_agent_turn(text="Here is more detail.")])
    app = create_agent_test_app(provider)
    with TestClient(app) as client:
        cross_user = client.post(
            "/agent/chat",
            headers={"Authorization": f"Bearer {issue_token(other)['access_token']}"},
            json={
                "message": "Continue",
                "conversation_id": conversation_id,
                "consent_to_external_processing": True,
            },
        )
        followup = client.post(
            "/agent/chat",
            headers={"Authorization": f"Bearer {issue_token(owner)['access_token']}"},
            json={
                "message": "Continue",
                "conversation_id": conversation_id,
                "consent_to_external_processing": True,
            },
        )

    assert cross_user.status_code == 404
    assert followup.status_code == 200
    assert followup.json()["conversation_id"] == conversation_id
    assert provider.tool_turns[0]["input_items"] == [
        {"role": "assistant", "content": "Earlier answer."},
        {"role": "user", "content": "Continue"},
    ]
    with TestingSessionLocal() as db:
        saved = db.query(AgentConversation).filter_by(id=conversation_id).one()
        history = json.loads(saved.history_json)
        assert history[-2:] == [
            {"role": "user", "content": "Continue"},
            {"role": "assistant", "content": "Here is more detail."},
        ]
        usage = db.query(AIUsageLog).one()
        assert usage.status == "success"
        assert usage.execution_status == "completed"
        assert usage.iteration_count == 1
        assert usage.tool_call_count == 0
        assert usage.duration_ms >= 0
        assert "Continue" not in (usage.error_code or "")


def test_agent_tools_recheck_resume_ownership_and_report_partial_failure():
    Base.metadata.create_all(bind=engine)
    student = _make_student("agent-tool-student@example.com")
    owner = _make_student("agent-resume-owner@example.com")
    with TestingSessionLocal() as db:
        resume = Resume(
            user_id=owner.id,
            resume_number=1,
            filename="resume.pdf",
            file_path="unused",
            extracted_text="Private resume data",
            skills='["Python"]',
        )
        db.add(resume)
        db.commit()
        db.refresh(resume)
        foreign_resume_id = resume.id

    provider = FakeAgentProvider(
        [
            _agent_turn(
                calls=[
                    (
                        "call-1",
                        "get_student_resume",
                        json.dumps({"resume_id": foreign_resume_id}),
                    )
                ]
            ),
            _agent_turn(text="I could not access that resume."),
        ]
    )
    app = create_agent_test_app(provider)
    with TestClient(app) as client:
        response = client.post(
            "/agent/chat",
            headers={"Authorization": f"Bearer {issue_token(student)['access_token']}"},
            json={
                "message": "Read resume",
                "consent_to_external_processing": True,
            },
        )

    assert response.status_code == 200
    assert response.json()["message"] == "I could not access that resume."
    assert response.json()["tool_activities"] == [
        {
            "tool_name": "get_student_resume",
            "status": "rejected",
            "summary": "Resume not found.",
        }
    ]
    assert "Private resume data" not in str(response.json())
    assert len(provider.tool_turns) == 2
    assert provider.tool_turns[1]["input_items"][-1]["type"] == "function_call_output"
    assert '"code":"resume_not_found"' in provider.tool_turns[1]["input_items"][-1]["output"]


def test_agent_orchestrator_validates_calls_rejects_repeats_and_enforces_iteration_limit():
    import asyncio

    from pydantic import BaseModel, ConfigDict

    from agent.orchestrator import AgentRunState, CareerAgentOrchestrator
    from agent.tool_registry import (
        ToolExecutionContext,
        ToolExecutionError,
        ToolExecutionResult,
        ToolRegistry,
        ToolSpec,
    )
    from ai.services.ai_service import AIService

    class EchoArguments(BaseModel):
        model_config = ConfigDict(strict=True, extra="forbid")
        value: int

    executions = []

    async def echo_handler(context, arguments):
        del context
        executions.append(arguments.model_dump())
        return ToolExecutionResult(
            data={"value": arguments.model_dump()["value"]},
            summary="Echoed a value.",
        )

    registry = ToolRegistry(
        [
            ToolSpec(
                name="echo",
                description="Echo one value.",
                arguments_model=EchoArguments,
                handler=echo_handler,
            )
        ]
    )
    provider = FakeAgentProvider(
        [
            _agent_turn(calls=[("call-1", "echo", '{"value":1}')]),
            _agent_turn(calls=[("call-2", "echo", '{"value":1}')]),
            _agent_turn(text="The value was processed once."),
        ]
    )
    ai_settings = _ai_settings()
    service = AIService(provider, ai_settings)
    student = _make_student("agent-orchestrator@example.com")
    with TestingSessionLocal() as db:
        context = ToolExecutionContext(
            db=db,
            student=student,
            ai_service=service,
            selected_resume_id=None,
            selected_job_id=None,
            max_output_length=8000,
        )
        state = AgentRunState()
        result = asyncio.run(
            CareerAgentOrchestrator(
                ai_service=service,
                registry=registry,
                settings=_agent_settings(max_tool_calls=4),
            ).run(
                message="Echo",
                history=[],
                context=context,
                resume_options=[],
                state=state,
            )
        )

        invalid_context = context
        with pytest.raises(ToolExecutionError, match="arguments were invalid"):
            asyncio.run(registry.execute("echo", '{"value":"1"}', invalid_context))
        with pytest.raises(ToolExecutionError, match="not available"):
            asyncio.run(registry.execute("unregistered", "{}", invalid_context))

        limited_provider = FakeAgentProvider(
            [_agent_turn(calls=[("call-3", "echo", '{"value":2}')])]
        )
        limited_service = AIService(limited_provider, ai_settings)
        limited_state = AgentRunState()
        limited_result = asyncio.run(
            CareerAgentOrchestrator(
                ai_service=limited_service,
                registry=registry,
                settings=_agent_settings(max_iterations=1),
            ).run(
                message="Echo",
                history=[],
                context=ToolExecutionContext(
                    db=db,
                    student=student,
                    ai_service=limited_service,
                    selected_resume_id=None,
                    selected_job_id=None,
                    max_output_length=8000,
                ),
                resume_options=[],
                state=limited_state,
            )
        )

    assert result.message == "The value was processed once."
    assert state.tool_call_count == 2
    assert [item["status"] for item in state.activities] == ["completed", "rejected"]
    assert executions == [{"value": 1}, {"value": 2}]
    assert limited_result.status == "limit_reached"
    assert "iteration limit" in limited_result.message
    assert limited_state.iterations == 1
    assert len(limited_provider.tool_turns) == 1


def test_agent_orchestrator_enforces_token_and_response_length_limits():
    import asyncio

    from agent.orchestrator import AgentRunState, CareerAgentOrchestrator
    from agent.tool_registry import ToolExecutionContext, ToolRegistry
    from ai.services.ai_service import AIService

    Base.metadata.create_all(bind=engine)
    student = _make_student("agent-budget@example.com")
    ai_settings = _ai_settings()
    with TestingSessionLocal() as db:
        budget_provider = FakeAgentProvider([])
        budget_service = AIService(budget_provider, ai_settings)
        budget_state = AgentRunState()
        budget_result = asyncio.run(
            CareerAgentOrchestrator(
                ai_service=budget_service,
                registry=ToolRegistry([]),
                settings=_agent_settings(max_token_budget=1),
            ).run(
                message="Question",
                history=[],
                context=ToolExecutionContext(
                    db=db,
                    student=student,
                    ai_service=budget_service,
                    selected_resume_id=None,
                    selected_job_id=None,
                    max_output_length=8000,
                ),
                resume_options=[],
                state=budget_state,
            )
        )

        length_provider = FakeAgentProvider([_agent_turn(text="This is too long.")])
        length_service = AIService(length_provider, ai_settings)
        length_result = asyncio.run(
            CareerAgentOrchestrator(
                ai_service=length_service,
                registry=ToolRegistry([]),
                settings=_agent_settings(max_output_length=5),
            ).run(
                message="Question",
                history=[],
                context=ToolExecutionContext(
                    db=db,
                    student=student,
                    ai_service=length_service,
                    selected_resume_id=None,
                    selected_job_id=None,
                    max_output_length=5,
                ),
                resume_options=[],
                state=AgentRunState(),
            )
        )

    assert budget_result.status == "limit_reached"
    assert "token budget" in budget_result.message
    assert budget_state.iterations == 0
    assert budget_provider.tool_turns == []
    assert length_result.status == "limit_reached"
    assert "response length limit" in length_result.message


def test_agent_token_budget_caps_structured_tool_calls_and_stops_before_provider():
    import asyncio

    from ai.errors import AITokenBudgetExceededError
    from ai.services.ai_service import AIService
    from ai.services.resume_ai_service import ResumeAIService

    settings = _ai_settings()
    provider = FakeAIProvider(_ai_test_outputs())
    service = AIService(provider, settings, token_budget=1200)
    asyncio.run(
        ResumeAIService(service).analyze(
            resume_text="Python backend developer",
            known_skills=["Python"],
        )
    )

    assert 0 < provider.calls[0]["max_output_tokens"] < settings.max_output_tokens
    assert service.input_tokens_used == 23
    assert service.output_tokens_used == 17

    exhausted_provider = FakeAIProvider(_ai_test_outputs())
    exhausted_service = AIService(
        exhausted_provider,
        settings,
        token_budget=1,
    )
    with pytest.raises(AITokenBudgetExceededError):
        asyncio.run(
            ResumeAIService(exhausted_service).analyze(
                resume_text="Python",
                known_skills=["Python"],
            )
        )
    assert exhausted_provider.calls == []


def test_agent_provider_failure_is_logged_and_returned_safely():
    from ai.errors import AIProviderUnavailableError
    from models import AIUsageLog

    Base.metadata.create_all(bind=engine)
    student = _make_student("agent-provider-error@example.com")
    provider = FakeAgentProvider([AIProviderUnavailableError()])
    app = create_agent_test_app(provider)
    with TestClient(app) as client:
        response = client.post(
            "/agent/chat",
            headers={"Authorization": f"Bearer {issue_token(student)['access_token']}"},
            json={
                "message": "Help me",
                "consent_to_external_processing": True,
            },
        )

    assert response.status_code == 503
    assert response.json()["code"] == "ai_provider_unavailable"
    with TestingSessionLocal() as db:
        usage = db.query(AIUsageLog).one()
        assert usage.status == "error"
        assert usage.execution_status == "error"
        assert usage.error_code == "ai_provider_unavailable"
        assert usage.iteration_count == 1


def test_openai_agent_turn_uses_only_registered_non_stored_function_tools():
    import asyncio

    import httpx

    from ai.errors import AIInvalidResponseError
    from ai.providers.openai_provider import OpenAIProvider

    captured = {}

    def handler(request):
        captured["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "output": [
                    {
                        "type": "function_call",
                        "call_id": "call-1",
                        "name": "search_jobs",
                        "arguments": '{"query":"backend","location":null,"limit":5}',
                    }
                ],
                "usage": {"input_tokens": 12, "output_tokens": 4},
            },
        )

    tool = {
        "type": "function",
        "name": "search_jobs",
        "description": "Search jobs.",
        "parameters": {"type": "object", "properties": {}, "required": []},
        "strict": True,
    }
    provider = OpenAIProvider(
        _ai_settings(),
        transport=httpx.MockTransport(handler),
        retry_delay_seconds=0,
    )
    turn = asyncio.run(
        provider.generate_tool_turn(
            system_prompt="Only use registered tools.",
            input_items=[{"role": "user", "content": "Find backend roles"}],
            tools=[tool],
            max_output_tokens=100,
        )
    )

    assert captured["payload"]["store"] is False
    assert captured["payload"]["tools"] == [tool]
    assert captured["payload"]["parallel_tool_calls"] is False
    assert captured["payload"]["tool_choice"] == "auto"
    assert turn.tool_calls[0].call_id == "call-1"
    assert turn.tool_calls[0].name == "search_jobs"
    assert turn.usage.input_tokens == 12

    malformed_provider = OpenAIProvider(
        _ai_settings(),
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={
                    "status": "completed",
                    "output": [
                        {
                            "type": "function_call",
                            "name": "search_jobs",
                            "arguments": "{}",
                        }
                    ],
                },
            )
        ),
        retry_delay_seconds=0,
    )
    with pytest.raises(AIInvalidResponseError):
        asyncio.run(
            malformed_provider.generate_tool_turn(
                system_prompt="Test",
                input_items=[],
                tools=[tool],
                max_output_tokens=100,
            )
        )


def test_agent_execution_time_limit_returns_a_persisted_limit_status():
    from models import AIUsageLog, AgentConversation

    Base.metadata.create_all(bind=engine)
    student = _make_student("agent-timeout@example.com")
    provider = FakeAgentProvider(
        [_agent_turn(text="This response arrives too late.")],
        delay_seconds=0.05,
    )
    app = create_agent_test_app(
        provider,
        agent_settings=_agent_settings(max_execution_seconds=0.005),
    )
    with TestClient(app) as client:
        response = client.post(
            "/agent/chat",
            headers={"Authorization": f"Bearer {issue_token(student)['access_token']}"},
            json={
                "message": "Help me",
                "consent_to_external_processing": True,
            },
        )

    assert response.status_code == 200
    assert response.json()["status"] == "limit_reached"
    assert "execution time limit" in response.json()["message"]
    with TestingSessionLocal() as db:
        usage = db.query(AIUsageLog).one()
        conversation = db.query(AgentConversation).one()
        assert usage.status == "limit"
        assert usage.execution_status == "limit_reached"
        assert usage.error_code == "execution_timeout"
        assert json.loads(conversation.history_json)[-1]["role"] == "assistant"


def _grounded_claim(value, evidence, classification="extracted"):
    return {
        "value": value,
        "classification": classification,
        "evidence": [evidence],
        "confidence": "high",
    }


def _resume_intelligence_output(job_id=17, *, invalid_evidence=False, rewrite=None):
    summary_evidence = "not present in the resume" if invalid_evidence else (
        "Backend developer with Python."
    )
    return json.dumps(
        {
            "profile": {
                "professional_summary": _grounded_claim(
                    "Backend developer with Python.",
                    summary_evidence,
                ),
                "career_objective": None,
                "education": [],
                "technical_skills": [_grounded_claim("Python", "Python")],
                "soft_skills": [],
                "work_experience": [
                    {
                        "role_summary": _grounded_claim(
                            "Backend Engineer at Acme, 2021.",
                            "Backend Engineer at Acme, 2021.",
                        ),
                        "responsibilities": [
                            _grounded_claim(
                                "Built APIs used by 100 users.",
                                "Built APIs used by 100 users.",
                            )
                        ],
                        "achievements": [
                            _grounded_claim("Served 100 users.", "100 users")
                        ],
                    }
                ],
                "projects": [],
                "certifications": [],
                "achievements": [],
                "career_progression": [],
            },
            "strengths": [
                _grounded_claim(
                    "Demonstrated backend API experience.",
                    "Built APIs used by 100 users.",
                    classification="inferred",
                )
            ],
            "weaknesses": [],
            "improvements": [
                {
                    "category": "specificity",
                    "observed_gap": _grounded_claim(
                        "The impact can be stated more clearly.",
                        "Built APIs used by 100 users.",
                        classification="inferred",
                    ),
                    "recommendation": "Keep the outcome and scope next to the action.",
                    "suggested_rewrite": rewrite or "Built APIs used by 100 users.",
                }
            ],
            "career_suitability": (
                [
                    {
                        "job_id": job_id,
                        "rationale": _grounded_claim(
                            "The resume shows backend API experience.",
                            "Built APIs used by 100 users.",
                            classification="inferred",
                        ),
                    }
                ]
                if job_id is not None
                else []
            ),
        }
    )


def create_resume_intelligence_test_app(provider, settings):
    from ai.services.ai_service import AIService
    from api.resume_intelligence_routes import router as resume_intelligence_router

    app = FastAPI()
    app.include_router(resume_intelligence_router)
    app.state.ai_settings = settings
    app.state.ai_service = AIService(provider, settings)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return app


def test_resume_intelligence_requires_consent_and_persists_owned_evidence_report():
    from models import AIUsageLog, ResumeIntelligenceReport

    Base.metadata.create_all(bind=engine)
    owner = _make_student("resume-intelligence-owner@example.com")
    other = _make_student("resume-intelligence-other@example.com")
    with TestingSessionLocal() as db:
        job = Job(
            title="Backend Engineer",
            description="Build Python APIs.",
            required_skills=json.dumps(["Python"]),
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        resume = Resume(
            user_id=owner.id,
            resume_number=1,
            filename="resume.pdf",
            file_path="unused",
            extracted_text=(
                "Email: resume.owner@example.com, phone: 415-555-2671.\n"
                "Summary\nBackend developer with Python.\n"
                "Skills\nPython\n"
                "Experience\nBackend Engineer at Acme, 2021. "
                "Built APIs used by 100 users."
            ),
            skills=json.dumps(["Python"]),
        )
        db.add(resume)
        db.commit()
        db.refresh(resume)
        db.add(
            MatchResult(
                user_id=owner.id,
                resume_id=resume.id,
                job_id=job.id,
                skill_match=80,
                semantic_match=75,
                final_match=78.5,
                matched_skills=json.dumps(["Python"]),
                missing_skills=json.dumps([]),
            )
        )
        db.commit()
        resume_id = resume.id
        job_id = job.id
        owner_token = issue_token(owner)["access_token"]
        other_token = issue_token(other)["access_token"]

    provider = FakeAIProvider(
        {"resume_intelligence": _resume_intelligence_output(job_id)}
    )
    app = create_resume_intelligence_test_app(provider, _ai_settings())
    with TestClient(app) as client:
        owner_headers = {"Authorization": f"Bearer {owner_token}"}
        other_headers = {"Authorization": f"Bearer {other_token}"}
        no_consent = client.post(
            f"/resume-intelligence/{resume_id}/analyze",
            headers=owner_headers,
            json={},
        )
        invalid_consent = client.post(
            f"/resume-intelligence/{resume_id}/analyze",
            headers=owner_headers,
            json={"consent_to_external_processing": "true"},
        )
        assert no_consent.status_code == 400
        assert invalid_consent.status_code == 422
        assert provider.calls == []

        response = client.post(
            f"/resume-intelligence/{resume_id}/analyze",
            headers=owner_headers,
            json={"consent_to_external_processing": True},
        )
        hidden_report = client.get(
            f"/resume-intelligence/{resume_id}/report",
            headers=other_headers,
        )
        report_history = client.get(
            f"/resume-intelligence/{resume_id}/history",
            headers=owner_headers,
        )

        assert response.status_code == 200
        report = response.json()
        assert report["career_suitability"][0]["deterministic_match_score"] == 78.5
        assert report["profile"]["professional_summary"]["classification"] == "extracted"
        assert report["profile"]["professional_summary"]["evidence"] == [
            "Backend developer with Python."
        ]
        assert report["quality"]["overall_score"] is not None
        assert len(report_history.json()) == 1
        assert hidden_report.status_code == 404

        suggestion_id = report["improvements"][0]["suggestion_id"]
        decision = client.post(
            f"/resume-intelligence/reports/{report['report_id']}/suggestions/{suggestion_id}/decision",
            headers=owner_headers,
            json={"decision": "accepted"},
        )
        hidden_decision = client.post(
            f"/resume-intelligence/reports/{report['report_id']}/suggestions/{suggestion_id}/decision",
            headers=other_headers,
            json={"decision": "accepted"},
        )
        reloaded = client.get(
            f"/resume-intelligence/{resume_id}/report",
            headers=owner_headers,
        )

    assert decision.status_code == 200
    assert decision.json()["decision"] == "accepted"
    assert hidden_decision.status_code == 404
    assert reloaded.json()["improvements"][0]["decision"] == "accepted"
    submitted_prompt = provider.calls[0]["user_prompt"]
    assert "resume.owner@example.com" not in submitted_prompt
    assert "415-555-2671" not in submitted_prompt
    assert "[redacted email]" in submitted_prompt
    assert "[redacted phone]" in submitted_prompt
    with TestingSessionLocal() as db:
        assert db.query(ResumeIntelligenceReport).count() == 1
        assert db.query(AIUsageLog).one().status == "success"
        assert db.query(MatchResult).one().final_match == 78.5
        assert db.query(Resume).filter(Resume.id == resume_id).one().extracted_text.endswith(
            "Built APIs used by 100 users."
        )


@pytest.mark.parametrize(
    ("output", "expected_code"),
    [
        (_resume_intelligence_output(job_id=None, invalid_evidence=True), "ai_invalid_response"),
        (
            _resume_intelligence_output(job_id=None, rewrite="Improved 999% outcomes."),
            "ai_invalid_response",
        ),
    ],
)
def test_resume_intelligence_rejects_ungrounded_or_invented_output(output, expected_code):
    from models import AIUsageLog, ResumeIntelligenceReport

    Base.metadata.create_all(bind=engine)
    student = _make_student(f"resume-intelligence-invalid-{expected_code}-{len(output)}@example.com")
    with TestingSessionLocal() as db:
        resume = Resume(
            user_id=student.id,
            resume_number=1,
            filename="resume.pdf",
            file_path="unused",
            extracted_text=(
                "Summary\nBackend developer with Python.\nSkills\nPython\n"
                "Experience\nBackend Engineer at Acme, 2021. "
                "Built APIs used by 100 users."
            ),
            skills=json.dumps(["Python"]),
        )
        db.add(resume)
        db.commit()
        db.refresh(resume)
        resume_id = resume.id
        token = issue_token(student)["access_token"]

    provider = FakeAIProvider({"resume_intelligence": output})
    app = create_resume_intelligence_test_app(provider, _ai_settings())
    with TestClient(app) as client:
        response = client.post(
            f"/resume-intelligence/{resume_id}/analyze",
            headers={"Authorization": f"Bearer {token}"},
            json={"consent_to_external_processing": True},
        )

    assert response.status_code == 502
    assert response.json()["code"] == expected_code
    with TestingSessionLocal() as db:
        assert db.query(ResumeIntelligenceReport).count() == 0
        assert db.query(AIUsageLog).one().status == "error"


def test_resume_quality_does_not_score_unobservable_work_detail():
    from resume_intelligence.quality import evaluate_resume_quality

    result = evaluate_resume_quality("A short resume summary.", [])
    by_name = {category.name: category for category in result.categories}

    assert by_name["experience_specificity"].evaluated is False
    assert by_name["experience_specificity"].score is None
    assert by_name["career_narrative"].evaluated is False
    assert "Visual layout" in result.not_assessed[0]


@pytest.mark.parametrize(
    ("resume_text", "skills", "expected_code"),
    [
        ("", json.dumps(["Python"]), "resume_text_unavailable"),
        ("Backend developer with Python.", "{invalid", "stored_resume_data_invalid"),
    ],
)
def test_resume_intelligence_handles_missing_or_malformed_extraction(
    resume_text,
    skills,
    expected_code,
):
    Base.metadata.create_all(bind=engine)
    student = _make_student(f"resume-intelligence-input-{len(resume_text)}@example.com")
    with TestingSessionLocal() as db:
        resume = Resume(
            user_id=student.id,
            resume_number=1,
            filename="resume.pdf",
            file_path="unused",
            extracted_text=resume_text,
            skills=skills,
        )
        db.add(resume)
        db.commit()
        db.refresh(resume)
        resume_id = resume.id
        token = issue_token(student)["access_token"]

    provider = FakeAIProvider()
    app = create_resume_intelligence_test_app(provider, _ai_settings())
    with TestClient(app) as client:
        response = client.post(
            f"/resume-intelligence/{resume_id}/analyze",
            headers={"Authorization": f"Bearer {token}"},
            json={"consent_to_external_processing": True},
        )

    assert response.status_code == 422
    assert response.json()["code"] == expected_code
    assert provider.calls == []


def test_resume_intelligence_returns_provider_failure_without_saving_a_report():
    from ai.errors import AIProviderTimeoutError
    from models import AIUsageLog, ResumeIntelligenceReport

    Base.metadata.create_all(bind=engine)
    student = _make_student("resume-intelligence-timeout@example.com")
    with TestingSessionLocal() as db:
        resume = Resume(
            user_id=student.id,
            resume_number=1,
            filename="resume.pdf",
            file_path="unused",
            extracted_text="Backend developer with Python.",
            skills=json.dumps(["Python"]),
        )
        db.add(resume)
        db.commit()
        db.refresh(resume)
        resume_id = resume.id
        token = issue_token(student)["access_token"]

    provider = FakeAIProvider({"resume_intelligence": AIProviderTimeoutError()})
    app = create_resume_intelligence_test_app(provider, _ai_settings())
    with TestClient(app) as client:
        response = client.post(
            f"/resume-intelligence/{resume_id}/analyze",
            headers={"Authorization": f"Bearer {token}"},
            json={"consent_to_external_processing": True},
        )

    assert response.status_code == 504
    assert response.json()["code"] == "ai_provider_timeout"
    with TestingSessionLocal() as db:
        assert db.query(ResumeIntelligenceReport).count() == 0
        assert db.query(AIUsageLog).one().status == "error"


def test_career_agent_can_reuse_a_saved_resume_intelligence_report():
    from models import ResumeIntelligenceReport
    from resume_intelligence.schemas import ResumeIntelligenceData

    Base.metadata.create_all(bind=engine)
    student = _make_student("agent-resume-intelligence@example.com")
    profile = {
        "professional_summary": _grounded_claim(
            "Backend developer with Python.",
            "Backend developer with Python.",
        ),
        "career_objective": None,
        "education": [],
        "technical_skills": [_grounded_claim("Python", "Python")],
        "soft_skills": [],
        "work_experience": [],
        "projects": [],
        "certifications": [],
        "achievements": [],
        "career_progression": [],
    }
    with TestingSessionLocal() as db:
        resume = Resume(
            user_id=student.id,
            resume_number=1,
            filename="resume.pdf",
            file_path="unused",
            extracted_text="Backend developer with Python.",
            skills=json.dumps(["Python"]),
        )
        db.add(resume)
        db.commit()
        db.refresh(resume)
        data = ResumeIntelligenceData.model_validate(
            {
                "profile": profile,
                "known_skills": ["Python"],
                "quality": {
                    "overall_score": 75,
                    "evaluated_weight": 25,
                    "categories": [
                        {
                            "name": "section_coverage",
                            "weight": 25,
                            "score": 75,
                            "evaluated": True,
                            "explanation": "Three common sections were detected.",
                        }
                    ],
                    "not_assessed": ["Visual layout is not assessed."],
                },
                "strengths": [],
                "weaknesses": [],
                "improvements": [],
                "career_suitability": [],
                "limitations": [],
            }
        )
        db.add(
            ResumeIntelligenceReport(
                user_id=student.id,
                resume_id=resume.id,
                analysis_version="1",
                provider="openai",
                model="test-model",
                report_json=data.model_dump_json(),
            )
        )
        db.commit()
        resume_id = resume.id
        token = issue_token(student)["access_token"]

    provider = FakeAgentProvider(
        [
            _agent_turn(
                calls=[
                    (
                        "profile-call",
                        "get_detailed_resume_profile",
                        json.dumps({"resume_id": resume_id}),
                    )
                ]
            ),
            _agent_turn(text="Your profile shows backend development and Python."),
        ]
    )
    app = create_agent_test_app(provider)
    with TestClient(app) as client:
        response = client.post(
            "/agent/chat",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "message": "Review my detailed resume profile.",
                "resume_id": resume_id,
                "consent_to_external_processing": True,
            },
        )

    assert response.status_code == 200
    assert response.json()["message"] == "Your profile shows backend development and Python."
    assert response.json()["tool_activities"][0]["tool_name"] == (
        "get_detailed_resume_profile"
    )
    assert response.json()["tool_activities"][0]["status"] == "completed"


def test_phase6_profile_normalizes_duplicate_and_student_entered_evidence():
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        student = User(
            name="Learning Student",
            email="learning-profile@example.com",
            password_hash="unused",
            role="student",
        )
        db.add(student)
        db.commit()
        db.refresh(student)
        resume = Resume(
            user_id=student.id,
            resume_number=1,
            filename="resume.pdf",
            file_path="unused",
            extracted_text="Python and PostgreSQL project.",
            skills=json.dumps(["Python", "Postgres"]),
        )
        db.add(resume)
        db.commit()
        db.refresh(resume)
        db.add(
            StudentSkillEvidence(
                user_id=student.id,
                resume_id=resume.id,
                skill_name="Python",
                normalized_name="python",
                category="Programming languages",
                proficiency="Intermediate",
                evidence_source="student_entered",
                evidence_description="Built a Python API project.",
                confidence="medium",
                verification_status="student_entered",
            )
        )
        db.commit()
        token = issue_token(student)["access_token"]
        resume_id = resume.id

    app = create_ai_test_app(FakeAIProvider({}), _ai_settings())
    with TestClient(app) as client:
        response = client.get(
            "/skill-gap/profile",
            headers={"Authorization": f"Bearer {token}"},
            params={"resume_id": resume_id},
        )

    assert response.status_code == 200
    skills = {
        item["normalized_name"]: item
        for item in response.json()["skills"]
    }
    assert "python" in skills
    assert "postgresql" in skills
    assert skills["python"]["verification_status"] == "student_entered"
    assert skills["python"]["proficiency"] == "Intermediate"


def test_phase6_gap_analysis_required_preferred_and_cross_student_security():
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        owner = User(
            name="Owner",
            email="gap-owner@example.com",
            password_hash="unused",
            role="student",
        )
        other = User(
            name="Other",
            email="gap-other@example.com",
            password_hash="unused",
            role="student",
        )
        db.add_all([owner, other])
        db.commit()
        db.refresh(owner)
        db.refresh(other)
        resume = Resume(
            user_id=owner.id,
            resume_number=1,
            filename="resume.pdf",
            file_path="unused",
            extracted_text="Python API experience.",
            skills=json.dumps(["Python"]),
        )
        jobs = [
            Job(
                title="Python Engineer",
                description="Python is required. PostgreSQL is preferred.",
                required_skills=json.dumps(["Python", "PostgreSQL"]),
                location="Remote",
            ),
            Job(
                title="Backend Engineer",
                description="Python and PostgreSQL backend.",
                required_skills=json.dumps(["Python", "PostgreSQL"]),
                location="Remote",
            ),
        ]
        db.add_all([resume, *jobs])
        db.commit()
        db.refresh(resume)
        for job in jobs:
            db.refresh(job)
        resume_id = resume.id
        job_ids = [jobs[0].id, jobs[1].id]
        owner_token = issue_token(owner)["access_token"]
        other_token = issue_token(other)["access_token"]

    app = create_ai_test_app(FakeAIProvider({}), _ai_settings())
    with TestClient(app) as client:
        cross_resume = client.post(
            "/skill-gap/analyze",
            headers={"Authorization": f"Bearer {other_token}"},
            json={
                "resume_id": resume_id,
                "job_ids": job_ids,
                "career_goal": None,
                "consent_to_external_processing": False,
            },
        )
        report = client.post(
            "/skill-gap/analyze",
            headers={"Authorization": f"Bearer {owner_token}"},
            json={
                "resume_id": resume_id,
                "job_ids": job_ids,
                "career_goal": None,
                "consent_to_external_processing": False,
            },
        )
        general = client.post(
            "/skill-gap/analyze",
            headers={"Authorization": f"Bearer {owner_token}"},
            json={
                "resume_id": resume_id,
                "job_ids": [],
                "career_goal": "Backend software engineer",
                "consent_to_external_processing": False,
            },
        )

    assert cross_resume.status_code == 404
    assert report.status_code == 200
    assert report.json()["target_job_ids"] == job_ids
    assert report.json()["general_role_analysis"] is False
    normalized = {
        item["normalized_name"]: item
        for item in report.json()["priorities"]
    }
    assert "python" in normalized
    assert "postgresql" in normalized
    assert normalized["postgresql"]["priority"] in {"high", "medium"}
    assert general.status_code == 200
    assert general.json()["general_role_analysis"] is True
    assert general.json()["limitations"]


def test_phase6_roadmap_requires_consent_and_progress_requires_confirmation():
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        student = User(
            name="Roadmap Student",
            email="roadmap@example.com",
            password_hash="unused",
            role="student",
        )
        db.add(student)
        db.commit()
        db.refresh(student)
        resume = Resume(
            user_id=student.id,
            resume_number=1,
            filename="resume.pdf",
            file_path="unused",
            extracted_text="Python experience.",
            skills=json.dumps(["Python"]),
        )
        job = Job(
            title="Backend Engineer",
            description="Python and PostgreSQL required.",
            required_skills=json.dumps(["Python", "PostgreSQL"]),
        )
        db.add_all([resume, job])
        db.commit()
        db.refresh(resume)
        db.refresh(job)
        resume_id, job_id = resume.id, job.id
        token = issue_token(student)["access_token"]

    provider = FakeAIProvider(
        {"skillora_learning_roadmap": _learning_roadmap_output()}
    )
    app = create_ai_test_app(provider, _ai_settings())
    with TestClient(app) as client:
        headers = {"Authorization": f"Bearer {token}"}
        denied = client.post(
            "/learning/roadmaps",
            headers=headers,
            json={
                "resume_id": resume_id,
                "job_ids": [job_id],
                "career_goal": None,
                "consent_to_external_processing": False,
            },
        )
        report = client.post(
            "/skill-gap/analyze",
            headers=headers,
            json={
                "resume_id": resume_id,
                "job_ids": [job_id],
                "career_goal": None,
                "consent_to_external_processing": False,
            },
        )
        roadmap = client.post(
            "/learning/roadmaps",
            headers=headers,
            json={
                "gap_report_id": report.json()["report_id"],
                "resume_id": resume_id,
                "job_ids": [job_id],
                "career_goal": None,
                "consent_to_external_processing": True,
            },
        )
        activity_id = roadmap.json()["activities"][0]["activity_id"]
        unconfirmed = client.patch(
            f"/learning/activities/{activity_id}",
            headers=headers,
            json={
                "status": "completed",
                "personal_notes": "Finished a schema project.",
                "project_evidence": "Added a PostgreSQL schema project.",
                "completion_confirmed": False,
            },
        )
        completed = client.patch(
            f"/learning/activities/{activity_id}",
            headers=headers,
            json={
                "status": "completed",
                "personal_notes": "Finished a schema project.",
                "project_evidence": "Added a PostgreSQL schema project.",
                "completion_confirmed": True,
            },
        )
        progress = client.get(
            "/learning/progress",
            headers=headers,
            params={"roadmap_id": roadmap.json()["roadmap_id"]},
        )
        insights = client.get(
            "/learning/insights",
            headers=headers,
            params={
                "roadmap_id": roadmap.json()["roadmap_id"],
                "gap_report_id": report.json()["report_id"],
            },
        )

    assert denied.status_code == 400
    assert denied.json()["code"] == "consent_required"
    assert roadmap.status_code == 200
    assert len(roadmap.json()["activities"]) == 1
    assert unconfirmed.status_code == 400
    assert unconfirmed.json()["code"] == "completion_confirmation_required"
    assert completed.status_code == 200
    assert completed.json()["status"] == "completed"
    assert progress.status_code == 200
    assert progress.json()["completed_activities"] == 1
    assert progress.json()["completion_percentage"] == 100
    assert insights.status_code == 200
    assert insights.json()["completed_activities"] == 1
    assert "readiness score" in insights.json()["caveat"]


def test_phase8_readiness_progress_recommendations_and_timeline_use_real_records():
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        student = User(
            name="Career Intelligence Student",
            email="career-intelligence@example.com",
            password_hash="unused",
            role="student",
        )
        db.add(student)
        db.commit()
        db.refresh(student)
        resume = Resume(
            user_id=student.id,
            resume_number=1,
            filename="resume.pdf",
            file_path="unused",
            extracted_text="Python API project.",
            skills=json.dumps(["Python"]),
        )
        job = Job(
            title="Backend Engineer",
            description="Python and PostgreSQL required.",
            required_skills=json.dumps(["Python", "PostgreSQL"]),
        )
        db.add_all([resume, job])
        db.commit()
        db.refresh(resume)
        db.refresh(job)
        match = MatchResult(
            user_id=student.id,
            resume_id=resume.id,
            job_id=job.id,
            skill_match=60,
            semantic_match=70,
            final_match=65,
            matched_skills=json.dumps(["Python"]),
            missing_skills=json.dumps(["PostgreSQL"]),
        )
        roadmap = LearningRoadmap(
            user_id=student.id,
            resume_id=resume.id,
            career_goal="Backend developer",
            target_job_ids_json=json.dumps([job.id]),
            roadmap_json=json.dumps(
                {
                    "learning_goal": "Become backend practice-ready",
                    "summary": "Practice PostgreSQL-backed APIs.",
                    "limitations": ["Advisory only."],
                    "stages": [],
                }
            ),
        )
        db.add_all([match, roadmap])
        db.commit()
        db.refresh(roadmap)
        activity = LearningActivity(
            roadmap_id=roadmap.id,
            user_id=student.id,
            stage="Practical application",
            skill_name="PostgreSQL",
            learning_objective="Build a SQL-backed API",
            prerequisites_json=json.dumps(["SQL"]),
            sequence=1,
            practical_exercises_json=json.dumps(["Write joins"]),
            mini_project="Build a database API",
            portfolio_project="Document the API",
            estimated_duration="2 weeks",
            completion_criteria="Submit project evidence",
            evidence_required="Project evidence",
            status="in_progress",
            project_evidence="A PostgreSQL API repository",
        )
        db.add(activity)
        db.commit()
        token = issue_token(student)["access_token"]

    app = create_ai_test_app(FakeAIProvider({}), _ai_settings())
    with TestClient(app) as client:
        headers = {"Authorization": f"Bearer {token}"}
        overview = client.get("/career-intelligence/overview", headers=headers)
        readiness = client.get("/career-intelligence/readiness", headers=headers)
        progress = client.get("/career-intelligence/progress", headers=headers)
        timeline = client.get("/career-intelligence/timeline", headers=headers)
        recommendations = client.get(
            "/career-intelligence/recommendations",
            headers=headers,
        )

    assert overview.status_code == 200
    assert overview.json()["saved_match_count"] == 1
    assert overview.json()["project_evidence_count"] == 1
    assert readiness.status_code == 200
    assert len(readiness.json()["dimensions"]) == 6
    assert all(
        "limitation" not in dimension
        for dimension in readiness.json()["dimensions"]
    )
    assert readiness.json()["limitation"]
    assert progress.status_code == 200
    assert progress.json()["learning_in_progress"] == 1
    assert timeline.status_code == 200
    assert any(
        event["event_type"] == "job_match_created"
        for event in timeline.json()
    )
    assert recommendations.status_code == 200
    assert recommendations.json()
    assert all(
        recommendation["supporting_evidence"] is not None
        for recommendation in recommendations.json()
    )


def test_phase8_career_goals_require_owner_and_explicit_completion():
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        owner = User(
            name="Goal Owner",
            email="goal-owner@example.com",
            password_hash="unused",
            role="student",
        )
        other = User(
            name="Goal Other",
            email="goal-other@example.com",
            password_hash="unused",
            role="student",
        )
        db.add_all([owner, other])
        db.commit()
        db.refresh(owner)
        db.refresh(other)
        owner_token = issue_token(owner)["access_token"]
        other_token = issue_token(other)["access_token"]

    app = create_ai_test_app(FakeAIProvider({}), _ai_settings())
    with TestClient(app) as client:
        created = client.post(
            "/career-goals",
            headers={"Authorization": f"Bearer {owner_token}"},
            json={
                "title": "Become a backend developer",
                "description": "Build portfolio-ready backend services.",
                "target_role": "Backend Engineer",
                "target_skill": "PostgreSQL",
                "target_date": None,
                "roadmap_id": None,
            },
        )
        goal_id = created.json()["goal_id"]
        cross_read = client.get(
            f"/career-goals/{goal_id}",
            headers={"Authorization": f"Bearer {other_token}"},
        )
        unconfirmed = client.post(
            f"/career-goals/{goal_id}/complete",
            headers={"Authorization": f"Bearer {owner_token}"},
            json={
                "completion_evidence": "Backend project completed",
                "completion_confirmed": False,
            },
        )
        completed = client.post(
            f"/career-goals/{goal_id}/complete",
            headers={"Authorization": f"Bearer {owner_token}"},
            json={
                "completion_evidence": "Backend project completed",
                "completion_confirmed": True,
            },
        )
        archived = client.post(
            f"/career-goals/{goal_id}/archive",
            headers={"Authorization": f"Bearer {owner_token}"},
        )

    assert created.status_code == 200
    assert created.json()["status"] == "not_started"
    assert cross_read.status_code == 404
    assert unconfirmed.status_code == 400
    assert unconfirmed.json()["code"] == "completion_confirmation_required"
    assert completed.status_code == 200
    assert completed.json()["status"] == "completed"
    assert completed.json()["completion_evidence"] == "Backend project completed"
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"


def test_phase7_memory_lifecycle_duplicate_sensitive_and_disabled_retrieval():
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        owner = User(
            name="Memory Owner",
            email="memory-owner@example.com",
            password_hash="unused",
            role="student",
        )
        other = User(
            name="Memory Other",
            email="memory-other@example.com",
            password_hash="unused",
            role="student",
        )
        db.add_all([owner, other])
        db.commit()
        db.refresh(owner)
        db.refresh(other)
        owner_token = issue_token(owner)["access_token"]
        other_token = issue_token(other)["access_token"]

    app = create_ai_test_app(FakeAIProvider({}), _ai_settings())
    with TestClient(app) as client:
        candidate = client.post(
            "/student-memory/candidates",
            headers={"Authorization": f"Bearer {owner_token}"},
            json={
                "category": "career_goals",
                "content": "Become a backend developer",
                "source_type": "student_stated",
                "confidence": "high",
            },
        )
        duplicate = client.post(
            "/student-memory/candidates",
            headers={"Authorization": f"Bearer {owner_token}"},
            json={
                "category": "career_goals",
                "content": "Become a backend developer",
                "source_type": "student_stated",
                "confidence": "high",
            },
        )
        sensitive = client.post(
            "/student-memory/candidates",
            headers={"Authorization": f"Bearer {owner_token}"},
            json={
                "category": "career_goals",
                "content": "My password is secret123",
                "source_type": "student_stated",
                "confidence": "high",
            },
        )
        memory_id = candidate.json()["memory_id"]
        approved = client.post(
            f"/student-memory/{memory_id}/approve",
            headers={"Authorization": f"Bearer {owner_token}"},
        )
        edited = client.patch(
            f"/student-memory/{memory_id}",
            headers={"Authorization": f"Bearer {owner_token}"},
            json={
                "category": "target_job_roles",
                "content": "Backend software engineer",
            },
        )
        cross_user = client.delete(
            f"/student-memory/{memory_id}",
            headers={"Authorization": f"Bearer {other_token}"},
        )
        disabled = client.patch(
            "/student-memory/settings",
            headers={"Authorization": f"Bearer {owner_token}"},
            json={"memory_enabled": False},
        )
        deleted = client.delete(
            f"/student-memory/{memory_id}",
            headers={"Authorization": f"Bearer {owner_token}"},
        )

    assert candidate.status_code == 200
    assert duplicate.json()["memory_id"] == candidate.json()["memory_id"]
    assert sensitive.status_code == 422
    assert sensitive.json()["code"] == "sensitive_memory_excluded"
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert edited.status_code == 200
    assert edited.json()["content"] == "Backend software engineer"
    assert cross_user.status_code == 404
    assert disabled.status_code == 200
    assert disabled.json()["memory_enabled"] is False
    assert deleted.json()["deleted"] is True


def test_phase7_orchestration_consent_routing_and_memory_disabled():
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        student = User(
            name="Orchestration Student",
            email="orchestration@example.com",
            password_hash="unused",
            role="student",
        )
        db.add(student)
        db.commit()
        db.refresh(student)
        resume = Resume(
            user_id=student.id,
            resume_number=1,
            filename="resume.pdf",
            file_path="unused",
            extracted_text="Python API experience.",
            skills=json.dumps(["Python"]),
        )
        job = Job(
            title="Backend Engineer",
            description="Python and PostgreSQL backend.",
            required_skills=json.dumps(["Python", "PostgreSQL"]),
        )
        db.add_all([resume, job])
        db.commit()
        db.refresh(resume)
        db.refresh(job)
        resume_id, job_id = resume.id, job.id
        token = issue_token(student)["access_token"]

    app = create_ai_test_app(FakeAIProvider({}), _ai_settings())
    with TestClient(app) as client:
        denied = client.post(
            "/career-orchestrator/chat",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "message": "What should I improve for backend development?",
                "consent_to_external_processing": False,
                "resume_id": resume_id,
                "job_id": job_id,
            },
        )
        career_guidance = client.post(
            "/career-orchestrator/chat",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "message": "I want to become a backend developer. What should I improve?",
                "consent_to_external_processing": True,
                "resume_id": resume_id,
                "job_id": job_id,
            },
        )
        cross_resume = client.post(
            "/career-orchestrator/chat",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "message": "Review my resume",
                "consent_to_external_processing": True,
                "resume_id": 999999,
                "job_id": None,
            },
        )

    assert denied.status_code == 400
    assert denied.json()["code"] == "consent_required"
    assert career_guidance.status_code == 200
    assert career_guidance.json()["intent"] == "career_guidance"
    assert career_guidance.json()["selected_specialists"] == [
        "resume_intelligence",
        "job_intelligence",
        "skill_gap_learning",
    ]
    assert len(career_guidance.json()["specialist_results"]) == 3
    assert career_guidance.json()["memory_candidates"]
    assert cross_resume.status_code == 404
