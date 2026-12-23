import { useEffect, useState } from "react";
import API from "../api";
import PageHeader, { EmptyState, LoadingState, StatCard } from "../components/UI";
import "../skill-gap-learning.css";

function responseMessage(error, fallback) {
  return error.response?.data?.message || error.response?.data?.detail || fallback;
}

function GapList({ title, items, emptyMessage }) {
  return (
    <section className="sgl-section">
      <h3>{title}</h3>
      {!items?.length ? (
        <p className="sgl-muted">{emptyMessage}</p>
      ) : (
        <div className="sgl-gap-list">
          {items.map((item) => (
            <article className="sgl-gap-card" key={item.normalized_name}>
              <div className="sgl-gap-heading">
                <strong>{item.skill_name}</strong>
                <span className={`sgl-priority sgl-priority-${item.priority}`}>
                  {item.priority} priority
                </span>
              </div>
              <p>{item.explanation}</p>
              <small>
                {item.category} · {item.classification.replaceAll("_", " ")} · {item.importance} importance
              </small>
              <p className="sgl-explanation">{item.priority_explanation}</p>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

export default function SkillGapLearning() {
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [resumes, setResumes] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [resumeId, setResumeId] = useState("");
  const [selectedJobIds, setSelectedJobIds] = useState([]);
  const [careerGoal, setCareerGoal] = useState("");
  const [consent, setConsent] = useState(false);
  const [profile, setProfile] = useState(null);
  const [report, setReport] = useState(null);
  const [roadmaps, setRoadmaps] = useState([]);
  const [roadmap, setRoadmap] = useState(null);
  const [progress, setProgress] = useState(null);
  const [evidence, setEvidence] = useState({
    skill_name: "",
    proficiency: "Unknown",
    evidence_description: "",
  });

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const [resumeResponse, jobResponse, profileResponse, roadmapResponse] =
          await Promise.all([
            API.get("/student/resumes"),
            API.get("/student/jobs/search"),
            API.get("/skill-gap/profile"),
            API.get("/learning/roadmaps"),
          ]);
        if (!active) return;
        const resumeList = resumeResponse.data.resumes || [];
        setResumes(resumeList);
        setJobs(jobResponse.data.jobs || []);
        setProfile(profileResponse.data);
        setRoadmaps(roadmapResponse.data.roadmaps || []);
        setResumeId(String(resumeList[0]?.resume_id || ""));
      } catch (requestError) {
        if (active) setError(responseMessage(requestError, "Could not load learning data."));
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, []);

  async function reloadProfile() {
    try {
      const response = await API.get("/skill-gap/profile", {
        params: resumeId ? { resume_id: Number(resumeId) } : {},
      });
      setProfile(response.data);
    } catch (requestError) {
      setError(responseMessage(requestError, "Could not load skill profile."));
    }
  }

  async function analyze() {
    if (busy || (!selectedJobIds.length && !careerGoal.trim())) return;
    setBusy("analyze");
    setError("");
    try {
      const response = await API.post("/skill-gap/analyze", {
        resume_id: resumeId ? Number(resumeId) : null,
        job_ids: selectedJobIds,
        career_goal: careerGoal.trim() || null,
        consent_to_external_processing: false,
      });
      setReport(response.data);
    } catch (requestError) {
      setError(responseMessage(requestError, "Could not analyze skill gaps."));
    } finally {
      setBusy("");
    }
  }

  async function saveEvidence(event) {
    event.preventDefault();
    if (!evidence.skill_name.trim() || !evidence.evidence_description.trim()) return;
    setBusy("evidence");
    setError("");
    try {
      await API.post("/skill-gap/profile/evidence", {
        skill_name: evidence.skill_name.trim(),
        proficiency: evidence.proficiency,
        evidence_description: evidence.evidence_description.trim(),
        resume_id: resumeId ? Number(resumeId) : null,
        confidence: "medium",
      });
      setEvidence({ skill_name: "", proficiency: "Unknown", evidence_description: "" });
      await reloadProfile();
    } catch (requestError) {
      setError(responseMessage(requestError, "Could not save student skill evidence."));
    } finally {
      setBusy("");
    }
  }

  async function createRoadmap() {
    if (!consent || busy) return;
    setBusy("roadmap");
    setError("");
    try {
      const response = await API.post("/learning/roadmaps", {
        gap_report_id: report?.report_id || null,
        resume_id: resumeId ? Number(resumeId) : null,
        job_ids: selectedJobIds,
        career_goal: careerGoal.trim() || null,
        consent_to_external_processing: true,
      });
      setRoadmap(response.data);
      setRoadmaps((current) => [
        {
          roadmap_id: response.data.roadmap_id,
          gap_report_id: response.data.gap_report_id,
          career_goal: response.data.career_goal,
          target_job_ids: response.data.target_job_ids,
          created_at: response.data.created_at,
        },
        ...current,
      ]);
    } catch (requestError) {
      setError(responseMessage(requestError, "Could not generate the learning roadmap."));
    } finally {
      setConsent(false);
      setBusy("");
    }
  }

  async function openRoadmap(roadmapId) {
    setBusy("open");
    setError("");
    try {
      const [roadmapResponse, progressResponse] = await Promise.all([
        API.get(`/learning/roadmaps/${roadmapId}`),
        API.get("/learning/progress", { params: { roadmap_id: roadmapId } }),
      ]);
      setRoadmap(roadmapResponse.data);
      setProgress(progressResponse.data);
    } catch (requestError) {
      setError(responseMessage(requestError, "Could not load learning progress."));
    } finally {
      setBusy("");
    }
  }

  async function updateActivity(activity, status) {
    setBusy(`activity-${activity.activity_id}`);
    setError("");
    try {
      const needsConfirmation = status === "completed";
      const payload = {
        status,
        personal_notes: activity.personal_notes || null,
        project_evidence: activity.project_evidence || null,
        completion_confirmed: needsConfirmation,
      };
      const response = await API.patch(
        `/learning/activities/${activity.activity_id}`,
        payload,
      );
      if (progress) {
        setProgress((current) => ({
          ...current,
          activities: current.activities.map((item) =>
            item.activity_id === response.data.activity_id ? response.data : item,
          ),
        }));
      }
      await openRoadmap(roadmap.roadmap_id);
    } catch (requestError) {
      setError(responseMessage(requestError, "Could not update learning progress."));
    } finally {
      setBusy("");
    }
  }

  function toggleJob(jobId) {
    setSelectedJobIds((current) =>
      current.includes(jobId)
        ? current.filter((id) => id !== jobId)
        : current.length < 5
          ? [...current, jobId]
          : current,
    );
  }

  if (loading) return <LoadingState message="Loading skill and learning data…" />;

  return (
    <div className="sgl-page">
      <PageHeader
        eyebrow="Skill gap and learning"
        title="Turn your evidence into an actionable learning path"
        description="Review verified, inferred, and student-entered skills without replacing deterministic match scores."
      />

      {error && <div className="alert alert-error" role="alert">{error}</div>}

      <div className="grid-2 section-gap">
        <section className="panel">
          <h2>My skill profile</h2>
          <label className="sgl-field">
            Resume
            <select value={resumeId} onChange={(event) => setResumeId(event.target.value)}>
              <option value="">All resumes</option>
              {resumes.map((resume) => (
                <option value={resume.resume_id} key={resume.resume_id}>
                  Resume {resume.resume_number} · {resume.filename}
                </option>
              ))}
            </select>
          </label>
          <button className="btn btn-secondary sgl-small-action" type="button" onClick={reloadProfile}>
            Refresh profile
          </button>
          {!profile?.skills?.length ? (
            <EmptyState title="No skill evidence" description="Add student evidence or upload a resume with extractable skills." />
          ) : (
            <div className="sgl-skill-list">
              {profile.skills.map((item) => (
                <article className="sgl-skill" key={item.normalized_name}>
                  <div>
                    <strong>{item.skill_name}</strong>
                    <span>{item.category}</span>
                  </div>
                  <div className="sgl-skill-meta">
                    <span>{item.proficiency}</span>
                    <span className={`sgl-status sgl-status-${item.verification_status}`}>
                      {item.verification_status.replaceAll("_", " ")}
                    </span>
                  </div>
                  <small>{item.evidence_description}</small>
                </article>
              ))}
            </div>
          )}
        </section>

        <section className="panel">
          <h2>Add student skill evidence</h2>
          <p className="sgl-muted">Student-entered evidence is not resume verification and must not be inferred as an automatic completion.</p>
          <form className="sgl-evidence-form" onSubmit={saveEvidence}>
            <label>
              Skill
              <input
                value={evidence.skill_name}
                onChange={(event) => setEvidence({ ...evidence, skill_name: event.target.value })}
                placeholder="For example: PostgreSQL"
              />
            </label>
            <label>
              Proficiency
              <select
                value={evidence.proficiency}
                onChange={(event) => setEvidence({ ...evidence, proficiency: event.target.value })}
              >
                {["Unknown", "Beginner", "Intermediate", "Advanced", "Expert"].map((level) => (
                  <option value={level} key={level}>{level}</option>
                ))}
              </select>
            </label>
            <label>
              Evidence
              <textarea
                value={evidence.evidence_description}
                onChange={(event) => setEvidence({ ...evidence, evidence_description: event.target.value })}
                placeholder="Describe a project, activity, or self-assessed skill."
                rows={4}
              />
            </label>
            <button className="btn btn-primary" type="submit" disabled={busy === "evidence"}>
              {busy === "evidence" ? "Saving…" : "Add evidence"}
            </button>
          </form>
        </section>
      </div>

      <section className="panel section-gap">
        <h2>Target career</h2>
        <div className="sgl-target-grid">
          <label>
            General career goal
            <input
              value={careerGoal}
              onChange={(event) => setCareerGoal(event.target.value)}
              placeholder="For example: backend software engineer"
              maxLength={300}
            />
          </label>
          <div>
            <span className="sgl-label">Existing jobs</span>
            <div className="sgl-job-list">
              {jobs.map((job) => (
                <label key={job.job_id} className="sgl-job-choice">
                  <input
                    type="checkbox"
                    checked={selectedJobIds.includes(job.job_id)}
                    onChange={() => toggleJob(job.job_id)}
                    disabled={!selectedJobIds.includes(job.job_id) && selectedJobIds.length >= 5}
                  />
                  <span><strong>{job.title}</strong><small>{job.company || "Company not provided"} · {job.location || "Location not provided"}</small></span>
                </label>
              ))}
            </div>
          </div>
        </div>
        <button
          className="btn btn-primary sgl-analyze"
          type="button"
          onClick={analyze}
          disabled={busy === "analyze" || (!selectedJobIds.length && !careerGoal.trim())}
        >
          {busy === "analyze" ? "Analyzing…" : "Analyze skill gaps"}
        </button>
      </section>

      {report && (
        <section className="panel section-gap">
          <h2>Skill gap analysis</h2>
          {report.general_role_analysis && (
            <div className="alert alert-info">
              This is a general career-role analysis, not a specific employer requirement.
            </div>
          )}
          <div className="grid-2 sgl-report-stats">
            <StatCard label="Required gaps" value={report.missing_required.length} />
            <StatCard label="Preferred gaps" value={report.missing_preferred.length} accent="amber" />
          </div>
          <GapList title="Already demonstrated" items={report.already_demonstrated} emptyMessage="No existing evidence matched the selected targets." />
          <GapList title="Partially demonstrated" items={report.partially_demonstrated} emptyMessage="No partial evidence was found." />
          <GapList title="Missing required skills" items={report.missing_required} emptyMessage="No missing required skills were identified." />
          <GapList title="Missing preferred skills" items={report.missing_preferred} emptyMessage="No missing preferred skills were identified." />
          <GapList title="Needs verification" items={report.needs_verification} emptyMessage="No inferred or unclear skills require verification." />
          {report.limitations?.length > 0 && (
            <div className="sgl-limitations">
              <strong>Limitations</strong>
              <ul>{report.limitations.map((item) => <li key={item}>{item}</li>)}</ul>
            </div>
          )}
          <label className="consent-field sgl-consent">
            <input
              type="checkbox"
              checked={consent}
              onChange={(event) => setConsent(event.target.checked)}
              disabled={Boolean(busy)}
            />
            I consent to sending the deterministic gap report and relevant skill profile to the configured external AI provider for roadmap generation.
          </label>
          <button
            className="btn btn-primary"
            type="button"
            onClick={createRoadmap}
            disabled={!consent || busy === "roadmap"}
          >
            {busy === "roadmap" ? "Generating…" : "Generate learning roadmap"}
          </button>
        </section>
      )}

      {roadmap && (
        <section className="panel section-gap">
          <h2>Learning roadmap</h2>
          <h3>{roadmap.learning_goal}</h3>
          <p>{roadmap.summary}</p>
          <div className="sgl-roadmap-list">
            {roadmap.activities.map((activity) => (
              <article className="sgl-roadmap-card" key={activity.activity_id}>
                <div className="sgl-roadmap-heading">
                  <div>
                    <span>{activity.stage}</span>
                    <strong>{activity.skill_name}</strong>
                  </div>
                  <span className={`sgl-status sgl-status-${activity.status}`}>
                    {activity.status.replaceAll("_", " ")}
                  </span>
                </div>
                <p>{activity.learning_objective}</p>
                {activity.prerequisites?.length > 0 && (
                  <p><strong>Prerequisites:</strong> {activity.prerequisites.join(" · ")}</p>
                )}
                <p><strong>Practical exercises:</strong> {activity.practical_exercises.join(" · ")}</p>
                <p><strong>Mini project:</strong> {activity.mini_project}</p>
                <p><strong>Portfolio project:</strong> {activity.portfolio_project}</p>
                {activity.estimated_duration && <p><strong>Estimated duration:</strong> {activity.estimated_duration}</p>}
                <p><strong>Completion criteria:</strong> {activity.completion_criteria}</p>
                <p><strong>Evidence required:</strong> {activity.evidence_required}</p>
                <div className="sgl-activity-evidence">
                  <label>
                    Personal notes
                    <textarea
                      value={activity.personal_notes || ""}
                      onChange={(event) => setRoadmap((current) => ({
                        ...current,
                        activities: current.activities.map((item) =>
                          item.activity_id === activity.activity_id
                            ? { ...item, personal_notes: event.target.value }
                            : item,
                        ),
                      }))}
                      rows={3}
                    />
                  </label>
                  <label>
                    Project or portfolio evidence
                    <textarea
                      value={activity.project_evidence || ""}
                      onChange={(event) => setRoadmap((current) => ({
                        ...current,
                        activities: current.activities.map((item) =>
                          item.activity_id === activity.activity_id
                            ? { ...item, project_evidence: event.target.value }
                            : item,
                        ),
                      }))}
                      rows={3}
                    />
                  </label>
                </div>
                <div className="sgl-progress-actions">
                  {["not_started", "in_progress", "completed"].map((status) => (
                    <button
                      type="button"
                      className="btn btn-secondary"
                      key={status}
                      disabled={busy === `activity-${activity.activity_id}` || activity.status === status}
                      onClick={() => updateActivity(activity, status)}
                    >
                      {status.replaceAll("_", " ")}
                    </button>
                  ))}
                </div>
              </article>
            ))}
          </div>
        </section>
      )}

      {roadmaps.length > 0 && (
        <section className="panel section-gap">
          <h2>Saved learning roadmaps</h2>
          <div className="sgl-roadmap-links">
            {roadmaps.map((item) => (
              <button
                type="button"
                className="btn btn-secondary"
                key={item.roadmap_id}
                onClick={() => openRoadmap(item.roadmap_id)}
              >
                Roadmap {item.roadmap_id}
                {item.career_goal ? ` · ${item.career_goal}` : ""}
              </button>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
