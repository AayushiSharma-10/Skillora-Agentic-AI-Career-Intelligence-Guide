# Skillora — Agentic AI Career Intelligence Platform

Skillora is a modular career intelligence platform migrated from the existing SkillLens functionality. It preserves resume, job matching, recommendations, and learning roadmaps, and adds opt-in LLM intelligence for evidence-backed resume profiles, job-match explanations, career insights, and a bounded student-facing career assistant. The assistant uses only validated, registered tools and does not replace deterministic matching or perform autonomous background actions.

## Project structure

```text
Skillora/
├── backend/
│   ├── api/
│   │   ├── routes.py              # Existing student/admin endpoints
│   │   ├── ai_routes.py           # Consent-gated AI endpoints
│   │   └── resume_intelligence_routes.py
│   ├── agent/                     # Bounded orchestration, tools, schemas, and routes
│   ├── ai/
│   │   ├── providers/             # Provider contract and OpenAI adapter
│   │   ├── prompts/               # Untrusted-input-aware prompt builders
│   │   ├── schemas/               # Strict structured output models
│   │   ├── services/              # Resume, job, and career services
│   │   └── validators/            # Structured response validation
│   ├── resume_intelligence/       # Evidence schemas, quality rubric, and analysis service
│   ├── job_intelligence/          # Evidence-backed job analysis and suitability
│   ├── migrations/                # Alembic schema history
│   ├── tests/                     # API and migration tests
│   ├── uploads/                   # Local runtime data; ignored by Git
│   ├── auth.py, config.py, database.py
│   ├── main.py                    # FastAPI app and startup lifecycle
│   ├── models.py, schemas.py       # SQLAlchemy and Pydantic models
│   ├── match_service.py            # Match pipeline
│   ├── job_service.py              # Shared job search query
│   ├── ai_matcher.py, semantic_matcher.py
│   ├── skill_extractor.py, skill_matcher.py
│   ├── recommendation_engine.py, roadmap_engine.py
│   ├── resume_parser.py, job_importer.py, ml_train.py
│   ├── seed.py                    # Optional initial admin account
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/            # Layouts, guards, reusable UI
│   │   ├── context/               # Authentication context
│   │   ├── pages/
│   │   ├── assets/, App.css, index.css
│   │   ├── api.js                 # Axios API client
│   │   └── auth.js                # Client session helpers
│   └── .env.example
├── ml/                            # Existing skill vocabulary and metadata
└── .gitignore
```

Semantic matching, skill extraction, recommendations, and roadmap generation remain separate from the HTTP layer. The Phase 3 `agent` package orchestrates a bounded set of those existing services; it does not replace their business logic. Job search is shared by the original API and the agent. The career-agent migration is additive and preserves existing users, jobs, resumes, and match results.

## Requirements

- Python 3.10 or newer
- Node.js 18 or newer
- PostgreSQL 13 or newer

## Configuration

Copy `backend/.env.example` to `backend/.env` and replace the placeholders:

```powershell
if (-not (Test-Path backend\.env)) {
  Copy-Item backend\.env.example backend\.env
}
```

Review and update `backend/.env`; the guarded copy above will not overwrite an existing local environment file. Required backend variables:

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | PostgreSQL SQLAlchemy URL, for example `postgresql+pg8000://user:password@localhost:5432/skillora` |
| `JWT_SECRET` | At least 32 characters; used to sign access tokens |
| `ADMIN_SECRET` | At least 16 characters; required for admin registration |
| `OPENAI_API_KEY` | Optional; enables AI endpoints and the Career Assistant when configured |

Generate secrets locally instead of reusing the example values:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Run the command twice, once for each secret.

Optional settings include `DEFAULT_ADMIN_NAME`, `DEFAULT_ADMIN_EMAIL`, and `DEFAULT_ADMIN_PASSWORD`. Set both email and password to seed an initial admin at startup, or leave both blank and register an admin at `/admin/register` using `ADMIN_SECRET`. Existing admin accounts are never renamed or have their passwords reset by the seed step.

`ACCESS_TOKEN_EXPIRE_MINUTES`, `MAX_UPLOAD_BYTES`, and comma-separated `CORS_ORIGINS` also have safe development defaults. For deployment, restrict CORS origins to the actual frontend origins and use HTTPS.

AI configuration is optional; the existing application works without a provider key. Set `AI_PROVIDER=openai` and `OPENAI_API_KEY` to enable AI features. `AI_MODEL` defaults to `gpt-6-luna`; `AI_TIMEOUT`, `AI_MAX_INPUT_LENGTH` (characters), `AI_MAX_OUTPUT_TOKENS`, and `AI_REQUESTS_PER_HOUR` bound provider calls and per-student usage. The server only sends resume-derived data after the student explicitly consents on each AI request. Resume contact email and North American phone numbers are redacted before transmission. Structured AI requests do not enable tools. Career-agent requests use only Skillora's registered function tools, disable provider response storage (`store: false`), and enforce application-side call, iteration, input, output, token, and time limits. The [OpenAI data controls documentation](https://developers.openai.com/api/docs/guides/your-data.md) states that Responses API content is not used for training by default, but standard abuse-monitoring logs may retain prompts and responses for up to 30 days; review current provider controls and retention terms before deployment.

The optional Phase 3 assistant settings are `AGENT_ENABLED`, `AGENT_MAX_ITERATIONS`, `AGENT_MAX_TOOL_CALLS`, `AGENT_MAX_EXECUTION_SECONDS`, `AGENT_MAX_INPUT_LENGTH`, `AGENT_MAX_HISTORY_MESSAGES`, `AGENT_MAX_OUTPUT_LENGTH`, `AGENT_MAX_TOKEN_BUDGET`, and `AGENT_CONVERSATION_RETENTION_DAYS`. Integer limits must be positive; history must retain at least two messages. Input token preflight uses a character-based estimate and provider-reported usage when available, so actual token billing can vary; character, output-token, call, iteration, and time limits still bound each request. Agent conversation records contain only bounded user/assistant messages; tool arguments, tool results, and hidden provider reasoning are not persisted in the application database. Expired conversations are removed during agent requests. Usage logs store execution status, iteration/call counts, duration, and token metadata without prompts or outputs.

For the frontend, copy `frontend/.env.example` to `frontend/.env.local` only when changing the API base URL. Vite defaults to `/api`, and its development server proxies that path to `http://127.0.0.1:8000`.

## Database setup

Create an empty PostgreSQL database, for example:

```sql
CREATE DATABASE skillora;
```

Set `DATABASE_URL` to that database. The app applies the Alembic migration on startup. The initial migration creates missing tables and adds the compatible `role`, `resume_number`, and job metadata columns to an existing SkillLens schema; it does not drop tables or user/job data. Back up a production database before applying any schema change.
The initial revision is forward-only; its downgrade intentionally does not remove tables or columns.

To inspect or apply migrations manually, run from `backend` with the environment configured:

```powershell
python -m alembic current
python -m alembic upgrade head
```

## Run locally

Backend:

```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) {
  Copy-Item .env.example .env
}
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Frontend, in a second terminal:

```powershell
Set-Location frontend
npm ci
npm run dev
```

Open `http://localhost:5173`. FastAPI Swagger is available at `http://127.0.0.1:8000/docs`; `/health` reports API and database availability.

## Preserved API workflows

Student:

- `POST /student/register`, `POST /student/login`, `GET /student/me`
- `POST /student/resume/upload`, `GET /student/resumes`
- `GET /student/jobs/search`, `GET /student/jobs/{job_id}`
- `POST /student/resume/{resume_id}/auto-match`
- `GET /student/resume/{resume_id}/recommendations`
- `GET /student/matches`, `GET /student/match/{resume_id}/{job_id}`

Admin:

- `POST /admin/register`, `POST /admin/login`, `GET /admin/me`
- `POST /admin/jobs`, `GET /admin/jobs`, `GET /admin/jobs/{job_id}`
- `PUT /admin/jobs/{job_id}`, `DELETE /admin/jobs/{job_id}`

The original `/register`, `/login`, `/resume/upload`, `/jobs`, `/jobs/{job_id}`, and `/match/{resume_id}/{job_id}` compatibility routes remain available. Students can only query resumes and matches associated with their account. Job deletion returns `409` while saved match results refer to that job, preserving match history rather than cascading data loss.

Resume uploads are limited by `MAX_UPLOAD_BYTES`, must declare PDF content type, and must contain a PDF header before they are stored and parsed.

Phase 2 AI endpoints (student JWT required):

- `GET /ai/health` reports whether a provider key is configured; it does not call the provider.
- `POST /ai/resumes/{resume_id}/analysis` returns a validated resume analysis.
- `POST /ai/jobs/{job_id}/explanation` requires `resume_id` and an existing saved match; the response returns saved deterministic skills and scores unchanged, adding only the separate AI explanation and suggestions.
- `POST /ai/resumes/{resume_id}/career-insights` uses the resume and up to five saved matches.

Each POST body must include `"consent_to_external_processing": true`. Responses have strict structured schemas. Skillora's `ai_usage_logs` table stores only user/feature/provider/model metadata, token counts, status, and error code—not prompts, resume text, or generated output. The default limit is 10 requests per student per hour. AI failures return a stable error object and do not produce fabricated fallback results. AI-generated guidance is advisory and must be verified.

Phase 3 career-agent endpoints (student JWT required):

- `GET /agent/health` reports readiness without calling the provider.
- `GET /agent/tools` returns the validated tool catalog.
- `POST /agent/chat` accepts a message, strict external-processing consent, and optional student-owned conversation/resume/job IDs. The JWT determines the student identity; IDs in tool arguments cannot override ownership checks.

The assistant reuses existing resume, saved-match, job-search, skill-gap, recommendation, and career-insight logic. Phase 5 adds `analyze_job_intelligence` for evidence-backed job analysis or resume-to-job suitability, and `compare_jobs` for existing job records and this student's saved matches. Existing `get_job_matches` continues to provide saved ranked recommendations. The assistant executes tools sequentially, validates every argument against a strict schema, rejects unknown or repeated calls, returns explicit limit statuses, and keeps conversation history bounded by the configured TTL and message limit. Run matching through the existing Match & Roadmap workflow before asking for an explanation of a saved match.

Phase 4 Resume Intelligence endpoints (student JWT required):

- `POST /resume-intelligence/{resume_id}/analyze` accepts `{"consent_to_external_processing": true}` and stores a versioned report.
- `GET /resume-intelligence/{resume_id}/report` returns the latest report; `GET /resume-intelligence/{resume_id}/history` lists up to 50 report summaries.
- `GET /resume-intelligence/reports/{report_id}` loads a prior report.
- `POST /resume-intelligence/reports/{report_id}/suggestions/{suggestion_id}/decision` records `{"decision": "accepted"}` or `{"decision": "rejected"}`. This records a review decision only; it never edits or saves a resume.

The service reuses the existing PDF text extraction, deterministic skill tags, AI provider, and saved job matches. Each reported claim includes exact resume evidence and is labeled as extracted or inferred; invalid evidence is rejected. Quality scores are a transparent content heuristic over extracted text. Visual layout, typography, spacing, and PDF formatting are not scored. Career-fit assessments refer only to saved matches and preserve their deterministic scores. The existing Career Assistant also has dedicated tools for profile, quality, strengths/weaknesses, improvements, and career suitability; it can reuse a saved report or create one after the chat request's consent.

Report history and suggestion decisions are stored in additive `resume_intelligence_reports` and `resume_suggestion_decisions` tables. The migration does not alter existing resumes, users, jobs, or match results. Reports include evidence excerpts but do not duplicate the full resume text. No report-retention or deletion workflow is currently provided; apply an appropriate data-retention policy before production deployment.

Phase 5 Job Intelligence endpoints (student JWT required):

- `POST /job-intelligence/jobs/{job_id}/analyze` accepts `{"consent_to_external_processing": true}` and creates a structured analysis of an existing database job. `GET /job-intelligence/jobs/{job_id}/analysis` returns the current cached analysis.
- `POST /job-intelligence/jobs/{job_id}/suitability` accepts `resume_id` and explicit consent. It validates resume ownership, redacts contact details, and returns evidence-backed findings plus an unchanged saved match snapshot when one exists.
- `POST /job-intelligence/compare` compares two to five existing job IDs and optionally returns this student's saved match rows for an owned resume.
- `GET /job-intelligence/recommendations?resume_id=...` returns this student's saved matches in their existing rank order. Optional `location`, `work_type`, and `skill` filters use existing job metadata and stored skill tags; `limit` is between 1 and 50.

Job analysis claims must cite exact excerpts from the stored description. Suitability claims must cite both job evidence and resume evidence; an unmentioned qualification is reported as not evidenced, not as proof that the student lacks it. AI assessments are advisory and never produce, recalculate, or update deterministic match scores. Comparison and recommendations read only existing database jobs and the authenticated student's `MatchResult` rows; run the existing matching workflow first if no saved result is available.

The additive `job_intelligence_analyses` table caches job-only analysis keyed by a fingerprint of the job's current stored fields; updating a job makes its old analysis unavailable for the new source version. It stores no student or resume data. Suitability reports are returned on demand and are not persisted. The source CSV has separate `Experience` and `Qualifications` columns, but the current importer does not preserve `Experience` as a dedicated model field; it merges selected text columns into `Job.description`. Consequently, structured analysis can only distinguish fields supported by the stored description and existing job metadata. Database skill tags are shown as tags, not automatically treated as must-have requirements.

Phase 6 Skill Gap and Learning endpoints (student JWT required):

- `GET /skill-gap/profile` returns normalized resume, saved-match, and student-entered skill evidence.
- `POST /skill-gap/profile/evidence` records explicit student-entered skill evidence.
- `POST /skill-gap/analyze` creates a deterministic gap report for an owned resume and selected existing jobs or a general career goal.
- `GET /skill-gap/reports/{report_id}` returns a saved report.
- `POST /learning/roadmaps` requires explicit consent and creates an AI-assisted practical roadmap.
- `GET /learning/roadmaps`, `GET /learning/roadmaps/{roadmap_id}`, `GET /learning/progress`, and `GET /learning/insights` provide saved roadmaps and learning insights.
- `PATCH /learning/activities/{activity_id}` records not-started, in-progress, or explicitly confirmed completed status plus notes and project evidence.

The Phase 6 migration `20261223_0005` is additive. It adds student-owned skill evidence, gap reports, roadmaps, and activities. It does not rewrite or delete existing users, resumes, jobs, matches, resume reports, or job analyses. Student-entered evidence remains separate from resume evidence, and progress completion requires explicit confirmation plus notes or project evidence. Roadmap activities do not prove a proficiency level or expert readiness.

Phase 6 reuses skill normalization, the existing resume and Job Intelligence records, saved deterministic match snapshots, the centralized AI provider, AI quotas, consent, usage logging, and the bounded Career Assistant tool registry. The Career Assistant includes `analyze_student_skill_gaps`, `generate_learning_roadmap`, and `update_learning_progress` for selected student contexts; it does not perform autonomous learning or modify resumes.

Phase 7 Student Memory and LangGraph orchestration:

- `GET /student-memory`, `POST /student-memory/candidates`, `POST /student-memory/{memory_id}/approve`, `POST /student-memory/{memory_id}/reject`, `PATCH /student-memory/{memory_id}`, `POST /student-memory/{memory_id}/archive`, and `DELETE /student-memory/{memory_id}` manage owned career memories.
- `GET /student-memory/settings` and `PATCH /student-memory/settings` control persistent memory retrieval.
- `POST /career-orchestrator/chat` runs the bounded LangGraph Career Orchestrator. It deterministically routes to Resume, Job, Skill Gap/Learning, or no specialist, then combines validated specialist summaries.
- Memory is not stored from every conversation. Candidates require explicit creation and approval, AI-inferred candidates remain distinguishable, and memory disabled prevents retrieval.
- Sensitive email addresses, phone numbers, passwords, API keys, secrets, tokens, and raw conversation/resume requests are rejected or excluded from memory content.
- LangGraph state is in-memory and request-scoped; no graph checkpoint database or vector store is used.

The additive `20261223_0006_student_memory` migration creates `student_memory_settings` and `student_career_memories`. It does not alter or remove existing users or intelligence records. The migration remains forward-safe and no previous migration is rewritten.

Install the new orchestration dependency from `backend/requirements.txt`:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

LangGraph 0.6.x is used as a bounded orchestration library. The workflow limits execution to five graph steps and uses an allowlisted deterministic specialist route. It does not create LangGraph checkpoints, execute arbitrary Python or shell commands, apply resume edits, or change deterministic match scores.

Phase 8 Career Intelligence:

- `GET /career-intelligence/overview` combines actual student-owned goals, resume status, skills, saved matches, learning progress, and project evidence.
- `GET /career-intelligence/readiness` reports separate resume, skill, job alignment, learning, portfolio, and career goal dimensions.
- `GET /career-intelligence/progress` summarizes real completed learning, in-progress work, remaining activities, project evidence, and goals.
- `GET /career-intelligence/timeline` builds an ordered timeline from existing resume, match, learning, project, goal, and approved-memory records.
- `GET /career-intelligence/recommendations` derives evidence-based next actions from existing gaps and records.
- `GET /career-goals`, `POST /career-goals`, `GET /career-goals/{goal_id}`, `PATCH /career-goals/{goal_id}`, `POST /career-goals/{goal_id}/complete`, and `POST /career-goals/{goal_id}/archive` manage student-owned career goals.

The additive `20261223_0007_career_goals` migration creates only the `career_goals` table. Readiness dimensions use documented status rules and no percentage or employment-prediction score. Missing evidence is reported as insufficient data, not as proof of inability. Career goal completion requires explicit confirmation and evidence. Existing deterministic match scores are read unchanged.

Career Assistant tools include `get_career_readiness_overview`, `get_career_progress`, and existing career, learning, and job tools. Goal creation and completion remain explicit REST or dashboard actions; the assistant does not silently complete goals or edit resumes.

## Verification

Run backend tests from `backend`:

```powershell
python -m pytest
```

Run frontend checks from `frontend`:

```powershell
npm run lint
npm run build
```

## Limitations and Current Scope

- PostgreSQL and credentials are required to start the full API; automated tests use an isolated test database.
- The repository includes `data/job_descriptions.csv`; startup imports its jobs when the database has none and retains existing PostgreSQL jobs.
- SentenceTransformer semantic matching downloads `all-MiniLM-L6-v2` when first needed. If unavailable, the existing word-overlap fallback is used.
- Uploaded PDFs are stored locally; production deployment should use private object storage, retention policies, and malware scanning.
- Automated AI tests use mocked provider responses; no live paid provider request was made.
- Full `npm run lint` still reports existing issues in `Dashboard.jsx`, `JobSearch.jsx`, and `Upload.jsx`; changed frontend files pass targeted lint and the production build passes.
- Resume Intelligence depends on machine-extractable PDF text; scanned/image-only resumes may not yield enough evidence. Its quality rubric does not assess visual design.
- Resume suggestions are advisory and never update the uploaded PDF or create a rewritten resume file.
- Job Intelligence can only analyze fields retained by the existing `Job` model; it does not enrich jobs from external boards or invent missing salary, location, experience, or education details.
- The career assistant is a bounded conversational agent; it does not include autonomous background work, job-board integrations, or deployment infrastructure.
