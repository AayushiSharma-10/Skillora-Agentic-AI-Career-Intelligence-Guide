import { useEffect, useState } from "react";
import API from "../api";
import PageHeader, { EmptyState, LoadingState } from "../components/UI";

export default function AdminJobs() {
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [jobs, setJobs] = useState([]);
  const [loading, setLoading] = useState(false);
  const [listLoading, setListLoading] = useState(true);
  const [editingJobId, setEditingJobId] = useState(null);
  const [editTitle, setEditTitle] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [savingJobId, setSavingJobId] = useState(null);
  const [deletingJobId, setDeletingJobId] = useState(null);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  async function loadJobs() {
    try {
      const response = await API.get("/admin/jobs");
      setJobs(response.data.jobs || []);
    } catch (err) {
      setError(err.response?.data?.detail || "Could not load jobs.");
    } finally {
      setListLoading(false);
    }
  }

  useEffect(() => {
    API.get("/admin/jobs")
      .then((response) => setJobs(response.data.jobs || []))
      .catch((err) => setError(err.response?.data?.detail || "Could not load jobs."))
      .finally(() => setListLoading(false));
  }, []);

  const handleCreate = async (e) => {
    e.preventDefault();
    setLoading(true);
    setError("");
    setSuccess("");
    try {
      const response = await API.post("/admin/jobs", { title, description });
      setSuccess(`"${response.data.title}" added — Job ID ${response.data.job_id}`);
      setTitle("");
      setDescription("");
      await loadJobs();
    } catch (err) {
      setError(err.response?.data?.detail || "Upload failed.");
    } finally {
      setLoading(false);
    }
  };

  const startEdit = (job) => {
    setEditingJobId(job.job_id);
    setEditTitle(job.title);
    setEditDescription(job.description);
    setError("");
    setSuccess("");
  };

  const handleUpdate = async (e, jobId) => {
    e.preventDefault();
    setSavingJobId(jobId);
    setError("");
    setSuccess("");
    try {
      const response = await API.put(`/admin/jobs/${jobId}`, {
        title: editTitle,
        description: editDescription,
      });
      setSuccess(`"${response.data.title}" updated.`);
      setEditingJobId(null);
      await loadJobs();
    } catch (err) {
      setError(err.response?.data?.detail || "Could not update job.");
    } finally {
      setSavingJobId(null);
    }
  };

  const handleDelete = async (job) => {
    if (!window.confirm(`Delete "${job.title}"? Saved matches prevent deletion.`)) {
      return;
    }
    setDeletingJobId(job.job_id);
    setError("");
    setSuccess("");
    try {
      await API.delete(`/admin/jobs/${job.job_id}`);
      setSuccess(`"${job.title}" deleted.`);
      await loadJobs();
    } catch (err) {
      setError(err.response?.data?.detail || "Could not delete job.");
    } finally {
      setDeletingJobId(null);
    }
  };

  return (
    <>
      <PageHeader
        eyebrow="Job database"
        title="Upload & manage jobs"
        description="Students search and auto-match against every role you add here."
      />

      <div className="grid-2 section-gap">
        <section className="panel panel-hover admin-panel">
          <h2>New job posting</h2>
          <p className="lede">Skills are extracted automatically from the description.</p>

          <form className="auth-form" onSubmit={handleCreate}>
            <div className="field">
              <label htmlFor="title">Job title</label>
              <input id="title" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Senior Backend Engineer" required />
            </div>
            <div className="field">
              <label htmlFor="description">Full description</label>
              <textarea
                id="description"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Include technologies, responsibilities, and requirements…"
                required
              />
            </div>
            {error && <div className="alert alert-error">{error}</div>}
            {success && <div className="alert alert-success">{success}</div>}
            <button className="btn btn-amber" type="submit" disabled={loading}>
              {loading ? "Uploading…" : "Publish to database"}
            </button>
          </form>
        </section>

        <section className="panel">
          <h2>All jobs ({jobs.length})</h2>
          {listLoading ? (
            <LoadingState />
          ) : jobs.length === 0 ? (
            <EmptyState title="Empty database" description="Upload jobs so students can match." />
          ) : (
            jobs.map((job) => (
              <div className="job-list-card" key={job.job_id}>
                {editingJobId === job.job_id ? (
                  <form className="auth-form" onSubmit={(e) => handleUpdate(e, job.job_id)}>
                    <div className="field">
                      <label htmlFor={`edit-title-${job.job_id}`}>Job title</label>
                      <input id={`edit-title-${job.job_id}`} value={editTitle} onChange={(e) => setEditTitle(e.target.value)} required />
                    </div>
                    <div className="field">
                      <label htmlFor={`edit-description-${job.job_id}`}>Full description</label>
                      <textarea id={`edit-description-${job.job_id}`} value={editDescription} onChange={(e) => setEditDescription(e.target.value)} required />
                    </div>
                    <div className="chip-row">
                      <button className="btn btn-amber" type="submit" disabled={savingJobId === job.job_id}>
                        {savingJobId === job.job_id ? "Saving…" : "Save changes"}
                      </button>
                      <button className="btn btn-ghost" type="button" onClick={() => setEditingJobId(null)}>
                        Cancel
                      </button>
                    </div>
                  </form>
                ) : (
                  <>
                    <div className="job-list-card-head">
                      <strong>{job.title}</strong>
                      <span className="chip">ID {job.job_id}</span>
                    </div>
                    <p>{job.description.slice(0, 140)}{job.description.length > 140 ? "…" : ""}</p>
                    <div className="chip-row">
                      {(job.required_skills || []).slice(0, 6).map((skill) => (
                        <span className="chip" key={skill}>{skill}</span>
                      ))}
                    </div>
                    <div className="chip-row">
                      <button className="btn btn-ghost" type="button" onClick={() => startEdit(job)}>Edit</button>
                      <button
                        className="btn btn-ghost"
                        type="button"
                        disabled={deletingJobId === job.job_id}
                        onClick={() => handleDelete(job)}
                      >
                        {deletingJobId === job.job_id ? "Deleting…" : "Delete"}
                      </button>
                    </div>
                  </>
                )}
              </div>
            ))
          )}
        </section>
      </div>
    </>
  );
}
