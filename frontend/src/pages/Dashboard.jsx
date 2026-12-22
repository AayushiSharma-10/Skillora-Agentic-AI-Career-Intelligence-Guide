import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import API from "../api";
import PageHeader, { EmptyState, LoadingState, StatCard } from "../components/UI";
import { getUserName, isNewUser } from "../auth";

export default function Dashboard() {
  const [resumes, setResumes] = useState([]);
  const [matches, setMatches] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [newUser, setNewUser] = useState(isNewUser);
  const [selectedResumeId, setSelectedResumeId] = useState("");
  const [careerConsent, setCareerConsent] = useState(false);
  const [careerLoading, setCareerLoading] = useState(false);
  const [careerError, setCareerError] = useState("");
  const [careerInsights, setCareerInsights] = useState(null);

  useEffect(() => {
    if (newUser) localStorage.removeItem("new_user");
  }, [newUser]);

  useEffect(() => {
    async function load() {
      setLoading(true);
      setError("");
      try {
        const [resumeRes, matchRes] = await Promise.all([
          API.get("/student/resumes"),
          API.get("/student/matches"),
        ]);
        const resumeList = resumeRes.data.resumes || [];
        setResumes(resumeList);
        if (resumeList[0]) setSelectedResumeId(String(resumeList[0].resume_id));
        setMatches(matchRes.data.matches || []);
      } catch (err) {
        setError(err.response?.data?.detail || "Could not load your dashboard.");
      } finally {
        setLoading(false);
      }
    }
    load();
  }, []);

  const generateCareerInsights = async () => {
    if (!selectedResumeId || !careerConsent) return;
    setCareerLoading(true);
    setCareerConsent(false);
    setCareerError("");
    setCareerInsights(null);
    try {
      const response = await API.post(`/ai/resumes/${selectedResumeId}/career-insights`, {
        consent_to_external_processing: true,
      });
      setCareerInsights(response.data);
    } catch (err) {
      setCareerError(
        err.response?.data?.message ||
          err.response?.data?.detail ||
          "Career insights could not be generated."
      );
    } finally {
      setCareerLoading(false);
    }
  };

  const topMatch = matches[0];

  return (
    <>
      <PageHeader
        eyebrow="Student dashboard"
        title={`${newUser ? "Welcome" : "Welcome back"}, ${getUserName() || "there"}`}
        description="Your resumes, matches, and recommendations are private to your account."
        action={
          <Link to="/match" className="btn btn-primary">
            Run auto-match
          </Link>
        }
      />

      {error && <div className="alert alert-error">{error}</div>}

      <div className="grid-3 section-gap">
        <StatCard label="My resumes" value={resumes.length} hint="Serial # per account" accent="teal" />
        <StatCard label="Saved matches" value={matches.length} hint="From job database" accent="blue" />
        <StatCard
          label="Best match"
          value={topMatch ? `${Number(topMatch.final_match || 0).toFixed(0)}%` : "—"}
          hint={topMatch?.job_title || "Run auto-match"}
          accent="amber"
        />
      </div>

      <section className="panel section-gap">
        <h2>AI career insights</h2>
        <p className="lede">
          Insights use the selected resume and up to five of your saved matches. Resume
          contact email and North American phone numbers are redacted before external
          processing; Skillora stores usage metadata, not resume text or prompts.
          Provider retention policies may still apply.
        </p>
        {resumes.length ? (
          <div className="field">
            <label htmlFor="careerResume">Resume for insights</label>
            <select
              id="careerResume"
              value={selectedResumeId}
              onChange={(e) => {
                setSelectedResumeId(e.target.value);
                setCareerConsent(false);
                setCareerInsights(null);
                setCareerError("");
              }}
            >
              {resumes.map((resume) => (
                <option key={resume.resume_id} value={resume.resume_id}>
                  Resume #{resume.resume_number} — {resume.filename}
                </option>
              ))}
            </select>
          </div>
        ) : (
          <EmptyState title="No resumes available" description="Upload a resume to generate career insights." />
        )}
        <label className="consent-field section-gap-sm">
          <input
            type="checkbox"
            checked={careerConsent}
            onChange={(e) => setCareerConsent(e.target.checked)}
          />
          I consent to sending this resume and saved-match summary to the configured external AI provider.
        </label>
        <button
          className="btn btn-secondary section-gap-sm"
          type="button"
          disabled={!resumes.length || !selectedResumeId || !careerConsent || careerLoading}
          onClick={generateCareerInsights}
        >
          {careerLoading ? "Generating insights…" : "Generate career insights"}
        </button>
        {careerError && <div className="alert alert-error section-gap-sm">{careerError}</div>}
        {careerLoading && <LoadingState message="Preparing career development suggestions…" />}
        {careerInsights && (
          <div className="section-gap-sm" aria-live="polite">
            <p className="field-hint">AI-generated suggestions may be inaccurate; verify before acting.</p>
            {[
              ["Career directions", careerInsights.career_directions],
              ["Suitable job categories", careerInsights.suitable_job_categories],
              ["Skill development priorities", careerInsights.skill_development_priorities],
              ["Career improvement suggestions", careerInsights.career_improvement_suggestions],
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
          </div>
        )}
      </section>

      <div className="grid-2 section-gap">
        <section className="panel panel-hover">
          <h2>Quick actions</h2>
          <p className="lede">Your workflow in three steps.</p>
          <div className="action-row">
            <Link to="/upload" className="action-tile">
              <span>01</span>
              <strong>Upload resume</strong>
              <small>PDF → Resume #n</small>
            </Link>
            <Link to="/jobs" className="action-tile">
              <span>02</span>
              <strong>Search jobs</strong>
              <small>Browse database</small>
            </Link>
            <Link to="/match" className="action-tile">
              <span>03</span>
              <strong>Get roadmap</strong>
              <small>Auto-match all</small>
            </Link>
          </div>
        </section>

        <section className="panel panel-hover">
          <h2>Top recommendation</h2>
          {loading ? (
            <LoadingState message="Finding your best match…" />
          ) : topMatch ? (
            <>
              <p className="lede">{topMatch.job_title}</p>
              <div className="match-preview">
                <div className="match-preview-score">{Number(topMatch.final_match || 0).toFixed(0)}%</div>
                <div className="chip-row">
                  <span className="chip">Skill {Number(topMatch.skill_match || 0).toFixed(0)}%</span>
                  <span className="chip">Semantic {Number(topMatch.semantic_match || 0).toFixed(0)}%</span>
                </div>
              </div>
              <Link to="/match" className="btn btn-secondary">View full roadmap</Link>
            </>
          ) : (
            <EmptyState
              title="No matches yet"
              description="Upload a resume and run auto-match against the job database."
              action={<Link to="/upload" className="btn btn-primary">Upload resume</Link>}
            />
          )}
        </section>
      </div>

      <div className="grid-2 section-gap">
        <section className="panel">
          <h2>My resumes</h2>
          {loading ? (
            <LoadingState />
          ) : resumes.length === 0 ? (
            <EmptyState title="No resumes" description="Upload your first PDF to get started." />
          ) : (
            resumes.map((resume) => (
              <div className="list-item list-item-rich" key={resume.resume_id}>
                <div>
                  <strong>Resume #{resume.resume_number}</strong>
                  <span>{resume.filename}</span>
                </div>
                <Link to="/match" className="btn btn-ghost">Match</Link>
              </div>
            ))
          )}
        </section>

        <section className="panel">
          <h2>Recent matches</h2>
          {loading ? (
            <LoadingState />
          ) : matches.length === 0 ? (
            <EmptyState title="No matches saved" description="Auto-match will rank jobs for you." />
          ) : (
            matches.slice(0, 6).map((match) => (
              <div className="list-item list-item-rich" key={match.match_id}>
                <div>
                  <strong>{match.job_title}</strong>
                  <span>Resume #{match.resume_number} · {Number(match.final_match || 0).toFixed(0)}%</span>
                </div>
                <span className="chip">{Number(match.final_match || 0).toFixed(0)}%</span>
              </div>
            ))
          )}
        </section>
      </div>
    </>
  );
}
