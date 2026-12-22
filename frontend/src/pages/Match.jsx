import { useEffect, useState } from "react";
import API from "../api";
import PageHeader, { EmptyState, LoadingState } from "../components/UI";
import RoadmapPanel from "../components/RoadmapPanel";
import ScoreRing, { ScoreBars } from "../components/ScoreRing";

function MatchResults({
  result,
  aiConsent,
  setAiConsent,
  aiExplanation,
  aiLoading,
  aiError,
  onExplain,
}) {
  if (!result) return null;
  return (
    <div className="match-results fade-in">
      <section className="panel panel-highlight">
        <h2>{result.job_title}</h2>
        <p className="lede">Resume #{result.resume_number || result.resume_id} · Job #{result.job_id}</p>
        <div className="score-wrap">
          <ScoreRing value={result.final_match} />
          <ScoreBars skill={result.skill_match} semantic={result.semantic_match} finalScore={result.final_match} />
        </div>
      </section>

      <div className="grid-2 section-gap">
        <section className="panel">
          <h2>Matched skills</h2>
          <div className="chip-row">
            {(result.matched_skills || []).length ? result.matched_skills.map((s) => (
              <span className="chip" key={s}>{s}</span>
            )) : <p className="empty">No overlap detected.</p>}
          </div>
        </section>
        <section className="panel">
          <h2>Missing skills</h2>
          <div className="chip-row">
            {(result.missing_skills || []).length ? result.missing_skills.map((s) => (
              <span className="chip chip-missing" key={s}>{s}</span>
            )) : <p className="empty">Strong alignment.</p>}
          </div>
        </section>
      </div>

      <section className="panel section-gap">
        <h2>Recommendations</h2>
        {(result.recommendations || []).map((rec, i) => (
          <div className="rec" key={`${rec.skill}-${i}`}>
            <div className="rec-top">
              <strong>{rec.skill}</strong>
              <span className="priority">{rec.priority}</span>
            </div>
            <p>{rec.reason}</p>
            {rec.project && <div className="project">Project: {rec.project}</div>}
          </div>
        ))}
      </section>

      <RoadmapPanel roadmap={result.roadmap} />

      <section className="panel section-gap">
        <h2>AI match explanation</h2>
        <p className="lede">
          This sends resume text and the selected job description to the configured
          external AI provider. Existing match scores are read-only and are not recalculated.
        </p>
        <label className="consent-field">
          <input
            type="checkbox"
            checked={aiConsent}
            onChange={(e) => setAiConsent(e.target.checked)}
          />
          I consent to external processing for this match explanation.
        </label>
        <button
          className="btn btn-secondary section-gap-sm"
          type="button"
          disabled={!aiConsent || aiLoading}
          onClick={onExplain}
        >
          {aiLoading ? "Generating explanation…" : "Explain this match with AI"}
        </button>
        {aiError && <div className="alert alert-error section-gap-sm">{aiError}</div>}
        {aiLoading && <LoadingState message="Generating a grounded match explanation…" />}
        {aiExplanation && (
          <div className="section-gap-sm" aria-live="polite">
            <p>{aiExplanation.match_explanation}</p>
            {[
              ["Important job requirements", aiExplanation.important_requirements],
              ["Suitability suggestions", aiExplanation.suitability_suggestions],
              ["Preparation topics", aiExplanation.preparation_topics],
            ].map(([title, items]) => (
              <div className="section-gap-sm" key={title}>
                <h3>{title}</h3>
                {items?.length ? (
                  <ul>{items.map((item, index) => <li key={`${title}-${index}`}>{item}</li>)}</ul>
                ) : (
                  <p className="empty">No information returned.</p>
                )}
              </div>
            ))}
            <p className="field-hint">AI-generated suggestions may be inaccurate; verify before acting.</p>
          </div>
        )}
      </section>
    </div>
  );
}

export default function Match() {
  const [resumes, setResumes] = useState([]);
  const [resumeId, setResumeId] = useState("");
  const [jobId, setJobId] = useState("");
  const [jobs, setJobs] = useState([]);
  const [jobQuery, setJobQuery] = useState("");
  const [autoLoading, setAutoLoading] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [error, setError] = useState("");
  const [autoMatches, setAutoMatches] = useState([]);
  const [selectedResult, setSelectedResult] = useState(null);
  const [aiConsent, setAiConsent] = useState(false);
  const [aiLoading, setAiLoading] = useState(false);
  const [aiError, setAiError] = useState("");
  const [aiExplanation, setAiExplanation] = useState(null);

  useEffect(() => {
    Promise.all([API.get("/student/resumes"), API.get("/student/jobs/search")]).then(([resumeRes, jobRes]) => {
      const jobList = jobRes.data.jobs || [];
      setJobs(jobList);
      if (jobList[0]) {
        setJobId(String(jobList[0].job_id));
        setJobQuery(`${jobList[0].title} — ${jobList[0].company || "Independent"}`);
      }
      const res = resumeRes;
      const list = res.data.resumes || [];
      setResumes(list);
      if (list[0]) setResumeId(String(list[0].resume_id));
    }).catch(() => setError("Could not load resumes and jobs."));
  }, []);

  const runAutoMatch = async () => {
    if (!resumeId) return setError("Upload a resume first.");
    setAutoLoading(true);
    setError("");
    setSelectedResult(null);
    setAiConsent(false);
    setAiError("");
    setAiExplanation(null);
    try {
      const response = await API.post(`/student/resume/${resumeId}/auto-match`, null, { params: { limit: 10 } });
      setAutoMatches(response.data.matches || []);
      if (response.data.matches?.[0]) setSelectedResult(response.data.matches[0]);
    } catch (err) {
      setError(err.response?.data?.detail || "Auto-match failed.");
    } finally {
      setAutoLoading(false);
    }
  };

  const runSingleMatch = async (e) => {
    e.preventDefault();
    if (!resumeId || !jobId) return setError("Select a resume and a job.");
    setDetailLoading(true);
    setError("");
    setSelectedResult(null);
    setAiConsent(false);
    setAiError("");
    setAiExplanation(null);
    try {
      const response = await API.get(`/student/match/${resumeId}/${jobId}`);
      setSelectedResult(response.data);
    } catch (err) {
      setError(err.response?.data?.detail || "Match failed.");
    } finally {
      setDetailLoading(false);
    }
  };

  const explainSelectedMatch = async () => {
    if (!aiConsent || !selectedResult) return;
    setAiLoading(true);
    setAiConsent(false);
    setAiError("");
    setAiExplanation(null);
    try {
      const response = await API.post(`/ai/jobs/${selectedResult.job_id}/explanation`, {
        resume_id: selectedResult.resume_id,
        consent_to_external_processing: true,
      });
      setAiExplanation(response.data);
    } catch (err) {
      setAiError(
        err.response?.data?.message ||
          err.response?.data?.detail ||
          "AI match explanation failed."
      );
    } finally {
      setAiLoading(false);
    }
  };

  return (
    <>
      <PageHeader
        eyebrow="Match & roadmap"
        title="Auto-match against the job database"
        description="Scan every job, get ranked recommendations, and open a personalized learning roadmap."
        action={
          <button className="btn btn-primary" type="button" onClick={runAutoMatch} disabled={autoLoading || !resumeId}>
            {autoLoading ? "Scanning…" : "Run auto-match"}
          </button>
        }
      />

      <section className="panel panel-hover">
        <div className="grid-2">
          <div className="field">
            <label htmlFor="resumeId">Select resume</label>
            {resumes.length ? (
              <select
                id="resumeId"
                value={resumeId}
                onChange={(e) => {
                  setResumeId(e.target.value);
                  setSelectedResult(null);
                  setAutoMatches([]);
                  setAiConsent(false);
                  setAiExplanation(null);
                  setAiError("");
                }}
              >
                {resumes.map((r) => (
                  <option key={r.resume_id} value={r.resume_id}>
                    Resume #{r.resume_number} — {r.filename}
                  </option>
                ))}
              </select>
            ) : (
              <EmptyState title="No resumes" description="Upload a resume first." />
            )}
          </div>
          <form className="auth-form" onSubmit={runSingleMatch}>
            <div className="field">
              <label htmlFor="jobSearch">Choose a job</label>
              <input
                id="jobSearch"
                list="job-options"
                value={jobQuery}
                onChange={(e) => {
                  const value = e.target.value;
                  setJobQuery(value);
                  const selected = jobs.find((job) => `${job.title} — ${job.company || "Independent"}` === value);
                  setJobId(selected ? String(selected.job_id) : "");
                  setSelectedResult(null);
                  setAiConsent(false);
                  setAiExplanation(null);
                  setAiError("");
                }}
                placeholder="Type a title, company, or location"
                required
              />
              <datalist id="job-options">
                {jobs.map((job) => (
                  <option key={job.job_id} value={`${job.title} — ${job.company || "Independent"}`}>
                    {job.location || "Location not listed"}
                  </option>
                ))}
              </datalist>
              <small className="field-hint">Select a matching suggestion; job IDs stay hidden.</small>
            </div>
            <button className="btn btn-secondary" type="submit" disabled={detailLoading}>
              {detailLoading ? "Analyzing…" : "Match this job"}
            </button>
          </form>
        </div>
        {error && <div className="alert alert-error section-gap-sm">{error}</div>}
      </section>

      {autoLoading && <LoadingState message="Matching against all jobs in the database…" />}

      {autoMatches.length > 0 && (
        <section className="panel section-gap">
          <h2>Top recommendations</h2>
          <div className="rec-grid">
            {autoMatches.map((match) => (
              <button
                type="button"
                key={`${match.job_id}-${match.resume_id}`}
                className={`rec-card${selectedResult?.job_id === match.job_id ? " selected" : ""}`}
                onClick={() => {
                  setSelectedResult(match);
                  setAiConsent(false);
                  setAiExplanation(null);
                  setAiError("");
                }}
              >
                <strong>{match.job_title}</strong>
                <span>{Number(match.final_match || 0).toFixed(0)}% fit</span>
                <div className="chip-row">
                  {(match.matched_skills || []).slice(0, 3).map((s) => (
                    <span className="chip" key={s}>{s}</span>
                  ))}
                </div>
              </button>
            ))}
          </div>
        </section>
      )}

      <MatchResults
        result={selectedResult}
        aiConsent={aiConsent}
        setAiConsent={setAiConsent}
        aiExplanation={aiExplanation}
        aiLoading={aiLoading}
        aiError={aiError}
        onExplain={explainSelectedMatch}
      />
    </>
  );
}
