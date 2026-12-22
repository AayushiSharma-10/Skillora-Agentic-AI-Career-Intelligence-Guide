import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import API from "../api";
import PageHeader, { EmptyState, LoadingState, StatCard } from "../components/UI";
import "../resume-intelligence.css";

function errorMessage(error, fallback) {
  return error.response?.data?.message || error.response?.data?.detail || fallback;
}

function EvidenceList({ items, emptyMessage = "No supported information found." }) {
  if (!items?.length) return <p className="empty">{emptyMessage}</p>;
  return (
    <ul className="ri-claims">
      {items.map((item, index) => (
        <li key={`${item.value}-${index}`}>
          <span>{item.value}</span>
          <small>
            {item.classification} · {item.confidence} confidence
          </small>
          <details>
            <summary>Evidence</summary>
            <ul>
              {item.evidence.map((quote, quoteIndex) => (
                <li key={`${quote}-${quoteIndex}`}><q>{quote}</q></li>
              ))}
            </ul>
          </details>
        </li>
      ))}
    </ul>
  );
}

function ClaimSection({ title, items }) {
  return (
    <section className="ri-section">
      <h3>{title}</h3>
      <EvidenceList items={items} />
    </section>
  );
}

function ResumeReport({ report, onDecision, decidingSuggestion }) {
  const { profile, quality } = report;
  return (
    <div className="ri-report">
      <div className="grid-2">
        <StatCard
          label="Content quality"
          value={quality.overall_score === null ? "Not scored" : `${quality.overall_score}/100`}
          hint={`${quality.evaluated_weight}% of the rubric was evaluable`}
          accent="teal"
        />
        <div className="panel">
          <h2>Existing skill tags</h2>
          <div className="chip-row">
            {report.known_skills.length ? report.known_skills.map((skill) => (
              <span className="chip" key={skill}>{skill}</span>
            )) : <p className="empty">No deterministic skill tags were extracted.</p>}
          </div>
        </div>
      </div>

      <section className="panel section-gap">
        <h2>Structured profile</h2>
        <p className="lede">
          Extracted facts and inferences are labeled separately. Expand each item to inspect its
          exact source evidence.
        </p>
        {profile.professional_summary && (
          <ClaimSection title="Professional summary" items={[profile.professional_summary]} />
        )}
        {profile.career_objective && (
          <ClaimSection title="Career objective" items={[profile.career_objective]} />
        )}
        <ClaimSection title="Education" items={profile.education} />
        <ClaimSection title="Technical skills" items={profile.technical_skills} />
        <ClaimSection title="Soft skills" items={profile.soft_skills} />
        <ClaimSection title="Experience" items={profile.work_experience.flatMap((item) => [
          item.role_summary,
          ...item.responsibilities,
          ...item.achievements,
        ])} />
        <ClaimSection title="Projects" items={profile.projects.flatMap((item) => [
          item.name,
          item.description,
          ...item.technologies,
          ...item.demonstrated_skills,
        ])} />
        <ClaimSection title="Certifications" items={profile.certifications} />
        <ClaimSection title="Achievements" items={profile.achievements} />
        <ClaimSection title="Career progression" items={profile.career_progression} />
      </section>

      <div className="grid-2 section-gap">
        <section className="panel">
          <h2>Quality rubric</h2>
          <ul className="ri-quality-list">
            {quality.categories.map((category) => (
              <li key={category.name}>
                <div className="ri-quality-heading">
                  <strong>{category.name.replaceAll("_", " ")}</strong>
                  <span>{category.evaluated ? `${category.score}/100` : "Not assessed"}</span>
                </div>
                <p>{category.explanation}</p>
              </li>
            ))}
          </ul>
          {quality.not_assessed.map((item) => <p className="ri-note" key={item}>{item}</p>)}
        </section>
        <section className="panel">
          <h2>Strengths</h2>
          <EvidenceList items={report.strengths} />
          <h2 className="ri-subheading">Development areas</h2>
          <EvidenceList items={report.weaknesses} />
        </section>
      </div>

      <section className="panel section-gap">
        <h2>Career suitability</h2>
        <p className="lede">
          Scores below are the existing deterministic match scores; this analysis does not
          recalculate or replace them.
        </p>
        {report.career_suitability.length ? (
          <div className="ri-job-fit-list">
            {report.career_suitability.map((fit) => (
              <article className="ri-job-fit" key={fit.job_id}>
                <div className="ri-quality-heading">
                  <strong>{fit.job_title}</strong>
                  <span>{fit.deterministic_match_score.toFixed(1)}% existing match</span>
                </div>
                <EvidenceList items={[fit.rationale]} />
              </article>
            ))}
          </div>
        ) : <p className="empty">No saved job matches were available for comparison.</p>}
      </section>

      <section className="panel section-gap">
        <h2>Improvement suggestions</h2>
        <p className="lede">
          Review suggestions before using them. Accepting or rejecting records your decision only;
          Skillora does not edit or save a rewritten resume.
        </p>
        {report.improvements.length ? (
          <div className="ri-suggestions">
            {report.improvements.map((suggestion) => (
              <article className="ri-suggestion" key={suggestion.suggestion_id}>
                <span className="chip">{suggestion.category}</span>
                <h3>Observed gap</h3>
                <EvidenceList items={[suggestion.observed_gap]} />
                <p>{suggestion.recommendation}</p>
                {suggestion.suggested_rewrite && (
                  <blockquote>{suggestion.suggested_rewrite}</blockquote>
                )}
                {suggestion.decision ? (
                  <p className="ri-decision" role="status">
                    Decision recorded: {suggestion.decision}
                  </p>
                ) : (
                  <div className="btn-row">
                    <button
                      className="btn btn-primary"
                      type="button"
                      disabled={Boolean(decidingSuggestion)}
                      onClick={() => onDecision(suggestion, "accepted")}
                    >
                      {decidingSuggestion === suggestion.suggestion_id ? "Saving…" : "Accept"}
                    </button>
                    <button
                      className="btn btn-secondary"
                      type="button"
                      disabled={Boolean(decidingSuggestion)}
                      onClick={() => onDecision(suggestion, "rejected")}
                    >
                      Reject
                    </button>
                  </div>
                )}
              </article>
            ))}
          </div>
        ) : <p className="empty">No improvement suggestions were returned.</p>}
      </section>

      {report.limitations.length > 0 && (
        <aside className="alert alert-info section-gap" aria-label="Analysis limitations">
          <strong>Analysis limitations</strong>
          <ul>{report.limitations.map((item) => <li key={item}>{item}</li>)}</ul>
        </aside>
      )}
    </div>
  );
}

export default function ResumeIntelligence() {
  const [resumes, setResumes] = useState([]);
  const [resumeId, setResumeId] = useState("");
  const [history, setHistory] = useState([]);
  const [report, setReport] = useState(null);
  const [consent, setConsent] = useState(false);
  const [loading, setLoading] = useState(true);
  const [analyzing, setAnalyzing] = useState(false);
  const [error, setError] = useState("");
  const [decidingSuggestion, setDecidingSuggestion] = useState("");

  useEffect(() => {
    let active = true;
    API.get("/student/resumes")
      .then((response) => {
        if (!active) return;
        const nextResumes = response.data.resumes || [];
        setResumes(nextResumes);
        setResumeId(nextResumes[0] ? String(nextResumes[0].resume_id) : "");
      })
      .catch((requestError) => {
        if (active) setError(errorMessage(requestError, "Could not load your resumes."));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!resumeId) {
      return undefined;
    }
    let active = true;
    Promise.all([
      API.get(`/resume-intelligence/${resumeId}/history`),
      API.get(`/resume-intelligence/${resumeId}/report`).catch((requestError) => {
        if (requestError.response?.status === 404) return { data: null };
        throw requestError;
      }),
    ])
      .then(([historyResponse, reportResponse]) => {
        if (!active) return;
        setHistory(historyResponse.data || []);
        setReport(reportResponse.data);
      })
      .catch((requestError) => {
        if (active) setError(errorMessage(requestError, "Could not load resume analysis history."));
      });
    return () => {
      active = false;
    };
  }, [resumeId]);

  async function analyzeResume() {
    if (!resumeId || !consent || analyzing) return;
    setAnalyzing(true);
    setError("");
    setConsent(false);
    try {
      const response = await API.post(`/resume-intelligence/${resumeId}/analyze`, {
        consent_to_external_processing: true,
      });
      setReport(response.data);
      const historyResponse = await API.get(`/resume-intelligence/${resumeId}/history`);
      setHistory(historyResponse.data || []);
    } catch (requestError) {
      setError(errorMessage(requestError, "Resume Intelligence analysis failed."));
    } finally {
      setAnalyzing(false);
    }
  }

  async function viewReport(reportId) {
    setError("");
    try {
      const response = await API.get(`/resume-intelligence/reports/${reportId}`);
      setReport(response.data);
    } catch (requestError) {
      setError(errorMessage(requestError, "Could not load the selected report."));
    }
  }

  async function recordDecision(suggestion, decision) {
    if (!report || decidingSuggestion) return;
    setDecidingSuggestion(suggestion.suggestion_id);
    setError("");
    try {
      const response = await API.post(
        `/resume-intelligence/reports/${report.report_id}/suggestions/${suggestion.suggestion_id}/decision`,
        { decision },
      );
      setReport((current) => ({
        ...current,
        improvements: current.improvements.map((item) => (
          item.suggestion_id === suggestion.suggestion_id ? response.data : item
        )),
      }));
    } catch (requestError) {
      setError(errorMessage(requestError, "Could not record your decision."));
    } finally {
      setDecidingSuggestion("");
    }
  }

  const selectedResume = resumes.find((item) => String(item.resume_id) === resumeId);

  return (
    <>
      <PageHeader
        eyebrow="Resume Intelligence"
        title="Understand the evidence in your resume"
        description="Review a structured profile, content-quality signals, supported career-fit insights, and suggestions you control."
      />

      {loading ? <LoadingState message="Loading your resume library…" /> : resumes.length === 0 ? (
        <EmptyState
          title="Upload a resume to begin"
          description="Resume Intelligence analyzes extracted PDF text and keeps the original file unchanged."
          action={<Link className="btn btn-primary" to="/upload">Upload a resume</Link>}
        />
      ) : (
        <section className="panel ri-controls">
          <label htmlFor="ri-resume">Resume</label>
          <select
            id="ri-resume"
            value={resumeId}
            onChange={(event) => {
              setError("");
              setReport(null);
              setHistory([]);
              setResumeId(event.target.value);
            }}
          >
            {resumes.map((resume) => (
              <option key={resume.resume_id} value={resume.resume_id}>
                Resume #{resume.resume_number} · {resume.filename}
              </option>
            ))}
          </select>
          <p className="lede">
            {selectedResume?.skills?.length || 0} existing deterministic skill tags.
            Contact email and North American phone numbers are redacted before AI processing.
          </p>
          <label className="consent-field">
            <input
              type="checkbox"
              checked={consent}
              onChange={(event) => setConsent(event.target.checked)}
            />
            I consent to sending this resume's extracted text to the configured external AI provider.
          </label>
          <button
            className="btn btn-primary section-gap-sm"
            type="button"
            disabled={!consent || analyzing}
            onClick={analyzeResume}
          >
            {analyzing ? "Analyzing…" : "Analyze resume"}
          </button>
        </section>
      )}

      {error && <div className="alert alert-error section-gap" role="alert">{error}</div>}
      {analyzing && <LoadingState message="Building evidence-backed resume insights…" />}

      {history.length > 0 && (
        <section className="panel section-gap">
          <h2>Analysis history</h2>
          <div className="ri-history-list">
            {history.map((item) => (
              <button
                className={`ri-history-item${report?.report_id === item.report_id ? " active" : ""}`}
                key={item.report_id}
                type="button"
                onClick={() => viewReport(item.report_id)}
              >
                <span>{new Date(item.created_at).toLocaleString()}</span>
                <span>
                  {item.overall_score === null ? "Not scored" : `${item.overall_score}/100`}
                </span>
              </button>
            ))}
          </div>
        </section>
      )}

      {report && (
        <ResumeReport
          report={report}
          onDecision={recordDecision}
          decidingSuggestion={decidingSuggestion}
        />
      )}
    </>
  );
}
