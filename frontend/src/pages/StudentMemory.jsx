import { useEffect, useState } from "react";
import API from "../api";
import PageHeader, { EmptyState, LoadingState } from "../components/UI";
import "../student-memory.css";

function messageFor(error, fallback) {
  return error.response?.data?.message || error.response?.data?.detail || fallback;
}

export default function StudentMemory() {
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [memories, setMemories] = useState([]);
  const [enabled, setEnabled] = useState(true);
  const [editing, setEditing] = useState(null);
  const [content, setContent] = useState("");
  const [category, setCategory] = useState("career_goals");

  async function load() {
    setLoading(true);
    setError("");
    try {
      const [memoryResponse, settingsResponse] = await Promise.all([
        API.get("/student-memory"),
        API.get("/student-memory/settings"),
      ]);
      setMemories(memoryResponse.data || []);
      setEnabled(settingsResponse.data.memory_enabled);
    } catch (requestError) {
      setError(messageFor(requestError, "Could not load student memory."));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    async function initialLoad() {
      try {
        const [memoryResponse, settingsResponse] = await Promise.all([
          API.get("/student-memory"),
          API.get("/student-memory/settings"),
        ]);
        if (!active) return;
        setMemories(memoryResponse.data || []);
        setEnabled(settingsResponse.data.memory_enabled);
      } catch (requestError) {
        if (active) setError(messageFor(requestError, "Could not load student memory."));
      } finally {
        if (active) setLoading(false);
      }
    }
    initialLoad();
    return () => {
      active = false;
    };
  }, []);

  async function updateSetting(nextEnabled) {
    setBusy("setting");
    setError("");
    try {
      const response = await API.patch("/student-memory/settings", {
        memory_enabled: nextEnabled,
      });
      setEnabled(response.data.memory_enabled);
    } catch (requestError) {
      setError(messageFor(requestError, "Could not update memory settings."));
    } finally {
      setBusy("");
    }
  }

  async function approve(memory) {
    setBusy(`approve-${memory.memory_id}`);
    try {
      await API.post(`/student-memory/${memory.memory_id}/approve`);
      await load();
    } catch (requestError) {
      setError(messageFor(requestError, "Could not approve memory."));
    } finally {
      setBusy("");
    }
  }

  async function reject(memory) {
    setBusy(`reject-${memory.memory_id}`);
    try {
      await API.post(`/student-memory/${memory.memory_id}/reject`);
      await load();
    } catch (requestError) {
      setError(messageFor(requestError, "Could not reject memory."));
    } finally {
      setBusy("");
    }
  }

  function beginEdit(memory) {
    setEditing(memory.memory_id);
    setContent(memory.content);
    setCategory(memory.category);
  }

  async function saveEdit() {
    if (!editing || !content.trim()) return;
    setBusy(`edit-${editing}`);
    try {
      await API.patch(`/student-memory/${editing}`, {
        category,
        content: content.trim(),
      });
      setEditing(null);
      setContent("");
      await load();
    } catch (requestError) {
      setError(messageFor(requestError, "Could not edit memory."));
    } finally {
      setBusy("");
    }
  }

  async function removeMemory(memory) {
    if (!window.confirm("Delete this career memory permanently?")) return;
    setBusy(`delete-${memory.memory_id}`);
    try {
      await API.delete(`/student-memory/${memory.memory_id}`);
      await load();
    } catch (requestError) {
      setError(messageFor(requestError, "Could not delete memory."));
    } finally {
      setBusy("");
    }
  }

  if (loading) return <LoadingState message="Loading student memory…" />;

  return (
    <div className="sm-page">
      <PageHeader
        eyebrow="Student memory"
        title="Control what Skillora remembers"
        description="Approve, edit, archive, or delete career context. Disabled memory is not retrieved by orchestration."
      />

      {error && <div className="alert alert-error" role="alert">{error}</div>}

      <section className="panel sm-setting">
        <div>
          <h2>Persistent career memory</h2>
          <p className="sm-muted">
            {enabled
              ? "Enabled: approved memory can be retrieved for relevant career requests."
              : "Disabled: approved memory remains stored but is not retrieved or used."}
          </p>
        </div>
        <button
          type="button"
          className={`btn ${enabled ? "btn-secondary" : "btn-primary"}`}
          disabled={busy === "setting"}
          onClick={() => updateSetting(!enabled)}
        >
          {busy === "setting"
            ? "Saving…"
            : enabled
              ? "Disable memory"
              : "Enable memory"}
        </button>
      </section>

      <section className="panel section-gap">
        <h2>Career memories</h2>
        {memories.length === 0 ? (
          <EmptyState
            title="No career memories"
            description="Approved and pending memory appears here after a student explicitly creates or confirms a candidate."
          />
        ) : (
          <div className="sm-list">
            {memories.map((memory) => (
              <article className="sm-card" key={memory.memory_id}>
                <div className="sm-card-heading">
                  <div>
                    <span className="sm-category">{memory.category.replaceAll("_", " ")}</span>
                    <strong>{memory.content}</strong>
                  </div>
                  <span className={`sm-status sm-status-${memory.status}`}>
                    {memory.status}
                  </span>
                </div>
                <p className="sm-muted">
                  {memory.source_type === "student_stated" ? "Student-stated" : "AI candidate"}
                  {" · "}
                  {memory.verification_status.replaceAll("_", " ")}
                  {" · "}
                  confidence is {memory.confidence}
                </p>

                {editing === memory.memory_id ? (
                  <div className="sm-edit">
                    <label>
                      Category
                      <select value={category} onChange={(event) => setCategory(event.target.value)}>
                        {[
                          "career_goals",
                          "target_job_roles",
                          "preferred_industries",
                          "existing_skills",
                          "learning_preferences",
                          "learning_progress",
                          "career_interests",
                          "project_interests",
                          "professional_preferences",
                          "career_milestones",
                        ].map((item) => (
                          <option value={item} key={item}>{item.replaceAll("_", " ")}</option>
                        ))}
                      </select>
                    </label>
                    <label>
                      Memory content
                      <textarea value={content} onChange={(event) => setContent(event.target.value)} maxLength={500} rows={3} />
                    </label>
                    <div className="sm-actions">
                      <button className="btn btn-primary" type="button" onClick={saveEdit} disabled={busy === `edit-${memory.memory_id}`}>
                        Save
                      </button>
                      <button className="btn btn-secondary" type="button" onClick={() => setEditing(null)}>Cancel</button>
                    </div>
                  </div>
                ) : (
                  <div className="sm-actions">
                    {memory.status === "pending" && (
                      <>
                        <button className="btn btn-primary" type="button" onClick={() => approve(memory)} disabled={busy === `approve-${memory.memory_id}`}>
                          Approve
                        </button>
                        <button className="btn btn-secondary" type="button" onClick={() => reject(memory)} disabled={busy === `reject-${memory.memory_id}`}>
                          Reject
                        </button>
                      </>
                    )}
                    {memory.status !== "rejected" && (
                      <button className="btn btn-secondary" type="button" onClick={() => beginEdit(memory)}>Edit</button>
                    )}
                    <button className="btn btn-ghost" type="button" onClick={() => removeMemory(memory)} disabled={busy === `delete-${memory.memory_id}`}>
                      Delete
                    </button>
                  </div>
                )}
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
