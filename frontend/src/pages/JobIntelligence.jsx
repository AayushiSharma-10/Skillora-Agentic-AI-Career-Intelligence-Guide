import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import API from "../api";
import { EmptyState, LoadingState } from "../components/UI";
import "../job-intelligence.css";

function responseMessage(error, fallback) {
  return error.response?.data?.message || error.response?.data?.detail || fallback;
}

function EvidenceList({ items = [], title = "Evidence" }) {
  if (items.length === 0) return null;
  return (
    <details className="ji-evidence">
      <summary>{title}</summary>
      <ul>
        {items.map((quote, index) => <li key={`${quote}-${index}`}>{quote}</li>)}
      </ul>
    </details>
  );
}

function MatchSnapshot({ match }) {
  if (!match) {
    return <p className="ji-muted">No saved match for this resume and job.</p>;
  }
  return (
    <div className="ji-match">
      <strong>Saved match: {match.final_match}%</strong>
      <span>Skills {match.skill_match}% · Semantic {match.semantic_match}%</span>
      <p>Matched: {match.matched_skills.join(", ") || "None recorded"}</p>
      <p>Not evidenced by the saved matcher: {match.missing_skills.join(", ") || "None recorded"}</p>
    </div>
  );
}

function JobClaims({ title, claims = [], requirement = false }) {
  return (
    <section className="ji-section">
      <h3>{title}</h3>
      {claims.length === 0 ? (
        <p className="ji-muted">Not stated in the available job description.</p>
      ) : (
        <ul className="ji-claims">
          {claims.map((item, index) => (
            <li key={`${item.claim}-${index}`}>
              <div className="ji-claim-heading">
                <strong>{item.claim}</strong>
                {requirement && (
                  <span>{item.category.replaceAll("_", " ")} · {item.importance.replaceAll("_", " ")}</span>
                )}
                <span>{item.classification}</span>
              </div>
              <EvidenceList items={item.evidence} title="Job evidence" />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export default function JobIntelligence() {
  const [searchParams] = useSearchParams();
  const [jobs, setJobs] = useState([]);
  const [resumes, setResumes] = useState([]);
  const [jobId, setJobId] = useState(searchParams.get("job_id") || "");
  const [resumeId, setResumeId] = useState("");
  const [consent, setConsent] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [analysisError, setAnalysisError] = useState("");
  const [analysis, setAnalysis] = useState(null);
  const [suitability, setSuitability] = useState(null);
  const [compareIds, setCompareIds] = useState([]);
  const [comparison, setComparison] = useState(null);
  const [recommendations, setRecommendations] = useState([]);
  const [filters, setFilters] = useState({ location: "", work_type: "", skill: "" });

  const selectedJob = useMemo(
    () => jobs.find((job) => String(job.job_id) === String(jobId)) || null,
    [jobs, jobId],
  );
  const visibleAnalysis = analysis?.job?.job_id === selectedJob?.job_id ? analysis : null;
  const visibleSuitability = suitability?.job?.job_id === selectedJob?.job_id
    ? suitability
    : null;
  const visibleAnalysisError = analysisError?.jobId === selectedJob?.job_id
    ? analysisError.message
    : "";

  useEffect(() => {
    let active = true;
    async function loadData() {
      setLoading(true);
      setError("");
      try {
        const [jobResponse, resumeResponse] = await Promise.all([
          API.get("/student/jobs/search"),
          API.get("/student/resumes"),
        ]);
        if (!active) return;
        const jobList = jobResponse.data.jobs || [];
        const resumeList = resumeResponse.data.resumes || [];
        setJobs(jobList);
        setResumes(resumeList);
        setJobId((current) => {
          const requestedId = searchParams.get("job_id") || current;
          return jobList.some((job) => String(job.job_id) === String(requestedId))
            ? String(requestedId)
            : String(jobList[0]?.job_id || "");
        });
        setResumeId((current) => {
          const requestedId = searchParams.get("resume_id") || current;
          return resumeList.some((resume) => String(resume.resume_id) === String(requestedId))
            ? String(requestedId)
            : String(resumeList[0]?.resume_id || "");
        });
      } catch (requestError) {
        if (active) setError(responseMessage(requestError, "Could not load jobs and resumes."));
      } finally {
        if (active) setLoading(false);
      }
    }
    loadData();
    return () => {
      active = false;
    };
  }, [searchParams]);

  useEffect(() => {
    if (!selectedJob) return undefined;
    let active = true;
    API.get(`/job-intelligence/jobs/${selectedJob.job_id}/analysis`)
      .then((response) => {
        if (active) setAnalysis(response.data);
      })
      .catch((requestError) => {
        if (!active || requestError.response?.status === 404) return;
        setAnalysisError({
          jobId: selectedJob.job_id,
          message: responseMessage(requestError, "Could not load the saved job analysis."),
        });
      });
    return () => {
      active = false;
    };
  }, [selectedJob]);

  async function runJobAnalysis() {
    if (!selectedJob || !consent || busy) return;
    setBusy("analysis");
    setError("");
    setAnalysisError(null);
    try {
      const response = await API.post(
        `/job-intelligence/jobs/${selectedJob.job_id}/analyze`,
        { consent_to_external_processing: true },
      );
      setAnalysis(response.data);
    } catch (requestError) {
      setError(responseMessage(requestError, "Could not analyze this job."));
    } finally {
      setConsent(false);
      setBusy("");
    }
  }

  function changeJob(event) {
    setJobId(event.target.value);
    setAnalysis(null);
    setSuitability(null);
    setAnalysisError(null);
    setConsent(false);
  }

  function changeResume(event) {
    setResumeId(event.target.value);
    setSuitability(null);
    setConsent(false);
  }

  async function runSuitability() {
    if (!selectedJob || !resumeId || !consent || busy) return;
    setBusy("suitability");
    setError("");
    try {
      const response = await API.post(
        `/job-intelligence/jobs/${selectedJob.job_id}/suitability`,
        { resume_id: Number(resumeId), consent_to_external_processing: true },
      );
      setSuitability(response.data);
    } catch (requestError) {
      setError(responseMessage(requestError, "Could not assess resume suitability."));
    } finally {
      setConsent(false);
      setBusy("");
    }
  }

  function toggleCompare(job) {
    setCompareIds((current) => (
      current.includes(job.job_id)
        ? current.filter((id) => id !== job.job_id)
        : current.length < 5
          ? [...current, job.job_id]
          : current
    ));
  }

  async function compareSelectedJobs() {
    if (compareIds.length < 2 || busy) return;
    setBusy("comparison");
    setError("");
    try {
      const response = await API.post("/job-intelligence/compare", {
        job_ids: compareIds,
        resume_id: resumeId ? Number(resumeId) : null,
      });
      setComparison(response.data);
    } catch (requestError) {
      setError(responseMessage(requestError, "Could not compare these jobs."));
    } finally {
      setBusy("");
    }
  }

  async function loadRecommendations(event) {
    event.preventDefault();
    if (!resumeId || busy) return;
    setBusy("recommendations");
    setError("");
    try {
      const params = { resume_id: Number(resumeId), limit: 20 };
      Object.entries(filters).forEach(([key, value]) => {
        if (value.trim()) params[key] = value.trim();
      });
      const response = await API.get("/job-intelligence/recommendations", { params });
      setRecommendations(response.data.recommendations || []);
    } catch (requestError) {
      setError(responseMessage(requestError, "Could not load saved job recommendations."));
    } finally {
      setBusy("");
    }
  }

  if (loading) return <LoadingState message="Loading job intelligence…" />;

  return (
    <div className="ji-page">
      <header className="page-header">
        <div className="page-header-copy">
          <span className="page-eyebrow">Job intelligence</span>
          <h1>Understand roles and your evidence of fit</h1>
          <p>Analyze existing jobs, compare saved matches, and review evidence without changing Skillora’s deterministic scores.</p>
        </div>
      </header>

      {error && <div className="alert alert-error" role="alert">{error}</div>}

      <section className="panel ji-controls">
        <label>
          Job
          <select value={jobId} onChange={changeJob}>
            {jobs.map((job) => (
              <option value={job.job_id} key={job.job_id}>
                {job.title}{job.company ? ` · ${job.company}` : ""}
              </option>
            ))}
          </select>
        </label>
        <label>
          Resume for suitability and saved matches
          <select value={resumeId} onChange={changeResume}>
            <option value="">Select a resume</option>
            {resumes.map((resume) => (
              <option value={resume.resume_id} key={resume.resume_id}>
                Resume {resume.resume_number} · {resume.filename}
              </option>
            ))}
          </select>
        </label>
      </section>

      {!selectedJob ? (
        <section className="panel section-gap">
          <EmptyState title="No jobs available" description="Add job records before using Job Intelligence." />
        </section>
      ) : (
        <>
          <div className="grid-2 section-gap">
            <section className="panel">
              <div className="ji-job-heading">
                <div>
                  <span className="page-eyebrow">Job {selectedJob.job_id}</span>
                  <h2>{selectedJob.title}</h2>
                </div>
                <Link
                  className="btn btn-secondary"
                  to={`/assistant?job_id=${selectedJob.job_id}${resumeId ? `&resume_id=${resumeId}` : ""}`}
                >
                  Ask Career Assistant
                </Link>
              </div>
              <p className="ji-meta">
                {[selectedJob.company, selectedJob.location, selectedJob.work_type, selectedJob.salary_range]
                  .filter(Boolean)
                  .join(" · ") || "No additional job metadata provided"}
              </p>
              <p className="ji-muted ji-tag-label">Database skill tags (not necessarily job requirements)</p>
              <div className="ji-tag-row">
                {(selectedJob.required_skills || []).map((skill) => (
                  <span className="chip" key={skill}>{skill}</span>
                ))}
              </div>
              <details className="ji-description">
                <summary>View source job description</summary>
                <p className="job-description">{selectedJob.description}</p>
              </details>
              {visibleAnalysisError && <div className="alert alert-error" role="alert">{visibleAnalysisError}</div>}
              <label className="consent-field">
                <input
                  type="checkbox"
                  checked={consent}
                  onChange={(event) => setConsent(event.target.checked)}
                  disabled={Boolean(busy)}
                />
                I consent to sending the selected job description, and my resume
                text only when I choose Assess my evidence, to the configured
                external AI provider for this request.
              </label>
              <div className="ji-actions">
                <button
                  className="btn btn-primary"
                  type="button"
                  onClick={runJobAnalysis}
                  disabled={!consent || Boolean(busy)}
                >
                  {busy === "analysis" ? "Analyzing…" : "Analyze job"}
                </button>
                <button
                  className="btn btn-amber"
                  type="button"
                  onClick={runSuitability}
                  disabled={!consent || !resumeId || Boolean(busy)}
                >
                  {busy === "suitability" ? "Assessing…" : "Assess my evidence"}
                </button>
              </div>
              <p className="ji-muted">AI analysis is advisory. It does not create or change a deterministic match score.</p>
              {visibleSuitability && <MatchSnapshot match={visibleSuitability.deterministic_match} />}
            </section>

            <section className="panel">
              <h2>Evidence-backed job analysis</h2>
              {!visibleAnalysis ? (
                <EmptyState
                  title="No current analysis"
                  description="Consent and select Analyze job to extract requirements supported by exact job-description quotes."
                />
              ) : (
                <div className="ji-report">
                  <p>{visibleAnalysis.summary}</p>
                  <EvidenceList items={visibleAnalysis.summary_evidence} title="Job evidence for summary" />
                  <JobClaims title="Requirements" claims={visibleAnalysis.requirements} requirement />
                  <JobClaims title="Responsibilities" claims={visibleAnalysis.responsibilities} />
                  <JobClaims title="Experience" claims={visibleAnalysis.experience_requirements} />
                  <JobClaims title="Education" claims={visibleAnalysis.education_requirements} />
                  <JobClaims title="Certifications" claims={visibleAnalysis.certifications} />
                  {visibleAnalysis.limitations?.length > 0 && (
                    <div className="ji-note">
                      <strong>Limitations</strong>
                      <ul>{visibleAnalysis.limitations.map((item) => <li key={item}>{item}</li>)}</ul>
                    </div>
                  )}
                </div>
              )}
            </section>
          </div>

          {visibleSuitability && (
            <section className="panel section-gap">
              <h2>Your evidence against this role</h2>
              <p>{visibleSuitability.summary}</p>
              <EvidenceList items={visibleSuitability.summary_evidence.job_evidence} title="Job evidence for summary" />
              <EvidenceList items={visibleSuitability.summary_evidence.resume_evidence} title="Resume evidence for summary" />
              <p className="ji-assessment">Assessment: {visibleSuitability.overall_assessment.replaceAll("_", " ")}</p>
              <ul className="ji-claims">
                {visibleSuitability.findings.map((finding, index) => (
                  <li key={`${finding.requirement}-${index}`}>
                    <div className="ji-claim-heading">
                      <strong>{finding.requirement}</strong>
                      <span>{finding.fit.replaceAll("_", " ")}</span>
                    </div>
                    <p>{finding.reasoning}</p>
                    <EvidenceList items={finding.job_evidence} title="Job evidence" />
                    <EvidenceList items={finding.resume_evidence} title="Resume evidence" />
                  </li>
                ))}
              </ul>
              {visibleSuitability.limitations?.length > 0 && (
                <div className="ji-note">
                  <strong>Limitations</strong>
                  <ul>{visibleSuitability.limitations.map((item) => <li key={item}>{item}</li>)}</ul>
                </div>
              )}
            </section>
          )}
        </>
      )}

      <section className="panel section-gap">
        <div className="ji-heading-row">
          <div>
            <h2>Compare existing jobs</h2>
            <p className="ji-muted">Comparison reads database records and saved match results only.</p>
          </div>
          <button
            className="btn btn-secondary"
            type="button"
            onClick={compareSelectedJobs}
            disabled={compareIds.length < 2 || Boolean(busy)}
          >
            {busy === "comparison" ? "Comparing…" : `Compare ${compareIds.length} jobs`}
          </button>
        </div>
        <div className="ji-job-list">
          {jobs.map((job) => (
            <label key={job.job_id} className="ji-job-choice">
              <input
                type="checkbox"
                checked={compareIds.includes(job.job_id)}
                onChange={() => toggleCompare(job)}
                disabled={!compareIds.includes(job.job_id) && compareIds.length >= 5}
              />
              <span><strong>{job.title}</strong><small>{job.company || "Company not provided"} · {job.location || "Location not provided"}</small></span>
            </label>
          ))}
        </div>
        {comparison && (
          <div className="ji-comparison">
            {comparison.jobs.map((item) => (
              <article className="ji-comparison-card" key={item.job.job_id}>
                <h3>{item.job.title}</h3>
                <p>{[item.job.company, item.job.location, item.job.work_type, item.job.salary_range].filter(Boolean).join(" · ")}</p>
                <MatchSnapshot match={item.saved_match} />
                {item.analysis && (
                  <div>
                    <strong>Requirements</strong>
                    <p>{item.analysis.requirements.map((requirement) => requirement.claim).join(" · ") || "Not available"}</p>
                  </div>
                )}
              </article>
            ))}
          </div>
        )}
      </section>

      <section className="panel section-gap">
        <h2>Saved-match recommendations</h2>
        <p className="ji-muted">Ranked only from existing saved match results; this view never recalculates scores.</p>
        <form className="ji-filter-form" onSubmit={loadRecommendations}>
          <label>Location<input value={filters.location} onChange={(event) => setFilters({ ...filters, location: event.target.value })} /></label>
          <label>Work type<input value={filters.work_type} onChange={(event) => setFilters({ ...filters, work_type: event.target.value })} /></label>
          <label>Stored skill tag<input value={filters.skill} onChange={(event) => setFilters({ ...filters, skill: event.target.value })} /></label>
          <button className="btn btn-primary" type="submit" disabled={!resumeId || Boolean(busy)}>
            {busy === "recommendations" ? "Loading…" : "Show recommendations"}
          </button>
        </form>
        {recommendations.length === 0 ? (
          <p className="ji-muted section-gap-sm">No saved recommendations loaded. Run matching from Match &amp; Roadmap first.</p>
        ) : (
          <div className="ji-recommendations">
            {recommendations.map((item) => (
              <article className="ji-recommendation" key={item.job.job_id}>
                <div><strong>{item.job.title}</strong><span>{item.job.company || "Company not provided"} · {item.job.location || "Location not provided"}</span></div>
                <MatchSnapshot match={item.saved_match} />
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
