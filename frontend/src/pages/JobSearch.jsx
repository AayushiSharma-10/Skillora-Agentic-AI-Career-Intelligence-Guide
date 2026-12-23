import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import API from "../api";
import PageHeader, { EmptyState, LoadingState } from "../components/UI";

export default function JobSearch() {
  const [query, setQuery] = useState("");
  const [jobs, setJobs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selectedJob, setSelectedJob] = useState(null);

  async function searchJobs(search = query) {
    setLoading(true);
    setError("");
    try {
      const response = await API.get("/student/jobs/search", { params: { q: search } });
      const list = response.data.jobs || [];
      setJobs(list);
      setSelectedJob(list[0] || null);
    } catch (err) {
      setError(err.response?.data?.detail || "Could not search jobs.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    async function loadInitialJobs() {
      setLoading(true);
      setError("");
      try {
        const response = await API.get("/student/jobs/search", { params: { q: "" } });
        if (!active) return;
        const list = response.data.jobs || [];
        setJobs(list);
        setSelectedJob(list[0] || null);
      } catch (err) {
        if (active) setError(err.response?.data?.detail || "Could not search jobs.");
      } finally {
        if (active) setLoading(false);
      }
    }
    loadInitialJobs();
    return () => {
      active = false;
    };
  }, []);

  return (
    <>
      <PageHeader
        eyebrow="Job search"
        title="Browse the job database"
        description="Search roles uploaded by admins. Select a job to view details and match your resume."
      />

      <section className="panel panel-hover">
        <form className="search-bar" onSubmit={(e) => { e.preventDefault(); searchJobs(query); }}>
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search by title, stack, or keywords…"
          />
          <button className="btn btn-primary" type="submit" disabled={loading}>
            {loading ? "Searching…" : "Search"}
          </button>
        </form>
      </section>

      {error && <div className="alert alert-error section-gap">{error}</div>}

      <div className="grid-2 section-gap">
        <section className="panel">
          <h2>Results ({jobs.length})</h2>
          {loading ? (
            <LoadingState message="Searching job database…" />
          ) : jobs.length === 0 ? (
            <EmptyState
              title="No jobs found"
              description="Try another search or ask an admin to upload roles."
            />
          ) : (
            jobs.map((job) => (
              <button
                type="button"
                key={job.job_id}
                className={`job-card${selectedJob?.job_id === job.job_id ? " selected" : ""}`}
                onClick={() => setSelectedJob(job)}
              >
                <strong>{job.title}</strong>
                <span>Job ID {job.job_id} · {(job.required_skills || []).length} skills</span>
                <div className="chip-row">
                  {(job.required_skills || []).slice(0, 4).map((skill) => (
                    <span className="chip" key={skill}>{skill}</span>
                  ))}
                </div>
              </button>
            ))
          )}
        </section>

        <section className="panel panel-sticky">
          <h2>Job details</h2>
          {!selectedJob ? (
            <EmptyState title="Select a job" description="Choose a role from the list to view the full description." />
          ) : (
            <>
              <div className="job-detail-head">
                <h3>{selectedJob.title}</h3>
                <span className="chip">ID {selectedJob.job_id}</span>
              </div>
              <p className="job-description">{selectedJob.description}</p>
              <div className="chip-row section-gap-sm">
                {(selectedJob.required_skills || []).map((skill) => (
                  <span className="chip" key={skill}>{skill}</span>
                ))}
              </div>
              <div className="ji-actions">
                <Link to="/match" className="btn btn-amber">Match my resume</Link>
                <Link
                  to={`/job-intelligence?job_id=${selectedJob.job_id}`}
                  className="btn btn-secondary"
                >
                  Explore job intelligence
                </Link>
              </div>
            </>
          )}
        </section>
      </div>
    </>
  );
}
