import { useEffect, useState } from "react";
import API from "../api";
import PageHeader, { EmptyState, LoadingState, StatCard } from "../components/UI";
import "../career-intelligence.css";

function errorMessage(error, fallback) {
  return error.response?.data?.message || error.response?.data?.detail || fallback;
}

export default function CareerIntelligence() {
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [overview, setOverview] = useState(null);
  const [readiness, setReadiness] = useState(null);
  const [progress, setProgress] = useState(null);
  const [timeline, setTimeline] = useState([]);
  const [recommendations, setRecommendations] = useState([]);
  const [goals, setGoals] = useState([]);
  const [goalDraft, setGoalDraft] = useState({
    title: "",
    description: "",
    target_role: "",
    target_skill: "",
  });

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const [
          overviewResponse,
          readinessResponse,
          progressResponse,
          timelineResponse,
          recommendationsResponse,
          goalsResponse,
        ] = await Promise.all([
          API.get("/career-intelligence/overview"),
          API.get("/career-intelligence/readiness"),
          API.get("/career-intelligence/progress"),
          API.get("/career-intelligence/timeline"),
          API.get("/career-intelligence/recommendations"),
          API.get("/career-goals"),
        ]);
        if (!active) return;
        setOverview(overviewResponse.data);
        setReadiness(readinessResponse.data);
        setProgress(progressResponse.data);
        setTimeline(timelineResponse.data || []);
        setRecommendations(recommendationsResponse.data || []);
        setGoals(goalsResponse.data || []);
      } catch (requestError) {
        if (active) setError(errorMessage(requestError, "Could not load career intelligence."));
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, []);

  async function reloadGoals() {
    const response = await API.get("/career-goals");
    setGoals(response.data || []);
  }

  async function createGoal(event) {
    event.preventDefault();
    if (!goalDraft.title.trim()) return;
    setBusy("goal-create");
    setError("");
    try {
      await API.post("/career-goals", {
        title: goalDraft.title.trim(),
        description: goalDraft.description.trim() || null,
        target_role: goalDraft.target_role.trim() || null,
        target_skill: goalDraft.target_skill.trim() || null,
        roadmap_id: null,
        target_date: null,
      });
      setGoalDraft({ title: "", description: "", target_role: "", target_skill: "" });
      await reloadGoals();
    } catch (requestError) {
      setError(errorMessage(requestError, "Could not create career goal."));
    } finally {
      setBusy("");
    }
  }

  async function updateGoal(goal, status) {
    setBusy(`goal-${goal.goal_id}`);
    setError("");
    try {
      await API.patch(`/career-goals/${goal.goal_id}`, { status });
      await reloadGoals();
    } catch (requestError) {
      setError(errorMessage(requestError, "Could not update career goal."));
    } finally {
      setBusy("");
    }
  }

  async function completeGoal(goal) {
    const evidence = window.prompt("Add completion evidence:");
    if (!evidence?.trim()) return;
    setBusy(`goal-${goal.goal_id}`);
    setError("");
    try {
      await API.post(`/career-goals/${goal.goal_id}/complete`, {
        completion_evidence: evidence.trim(),
        completion_confirmed: true,
      });
      await reloadGoals();
    } catch (requestError) {
      setError(errorMessage(requestError, "Could not complete career goal."));
    } finally {
      setBusy("");
    }
  }

  if (loading) return <LoadingState message="Loading career intelligence…" />;

  return (
    <div className="ci-page">
      <PageHeader
        eyebrow="Career intelligence"
        title="Your unified career development"
        description="Evidence from resumes, jobs, skill gaps, learning progress, projects, and approved goals."
      />

      {error && <div className="alert alert-error" role="alert">{error}</div>}

      {overview && (
        <section className="panel ci-overview">
          <h2>Career overview</h2>
          <div className="ci-stat-grid">
            <StatCard label="Saved job matches" value={overview.saved_match_count} />
            <StatCard label="Learning completed" value={overview.learning_completed} accent="teal" />
            <StatCard label="Learning remaining" value={overview.learning_remaining} accent="amber" />
            <StatCard label="Project evidence" value={overview.project_evidence_count} />
          </div>
          <div className="ci-overview-grid">
            <div>
              <strong>Resume status</strong>
              <p>{overview.resume_status}</p>
            </div>
            <div>
              <strong>Target roles</strong>
              <p>{overview.target_roles.join(", ") || "No target role selected"}</p>
            </div>
            <div>
              <strong>Demonstrated skills</strong>
              <p>{overview.demonstrated_skills.slice(0, 12).join(", ") || "No verified or student-entered skill evidence"}</p>
            </div>
            <div>
              <strong>Missing required skills</strong>
              <p>{overview.missing_required_skills.slice(0, 12).join(", ") || "No current gap report"}</p>
            </div>
          </div>
        </section>
      )}

      {readiness && (
        <section className="panel section-gap">
          <h2>Readiness dimensions</h2>
          <p className="ci-muted">{readiness.limitation}</p>
          <div className="ci-dimension-grid">
            {readiness.dimensions.map((dimension) => (
              <article className="ci-dimension" key={dimension.name}>
                <div className="ci-dimension-heading">
                  <h3>{dimension.name}</h3>
                  <span className={`ci-status ci-status-${dimension.status.toLowerCase().replaceAll(" ", "-")}`}>
                    {dimension.status}
                  </span>
                </div>
                <p>{dimension.explanation}</p>
                {dimension.supporting_evidence.length > 0 && (
                  <div>
                    <strong>Evidence</strong>
                    <ul>
                      {dimension.supporting_evidence.slice(0, 6).map((item, index) => (
                        <li key={`${item.label}-${index}`}>
                          {item.label}: {item.value}
                          <small>{item.source} · {item.classification}</small>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {dimension.missing_information.length > 0 && (
                  <p><strong>Missing:</strong> {dimension.missing_information.join("; ")}</p>
                )}
                {dimension.recommended_improvements.length > 0 && (
                  <p><strong>Improve:</strong> {dimension.recommended_improvements.join("; ")}</p>
                )}
              </article>
            ))}
          </div>
        </section>
      )}

      {progress && (
        <section className="panel section-gap">
          <h2>Career progress</h2>
          <div className="ci-stat-grid">
            <StatCard label="Resume improvements approved" value={progress.resume_improvements_approved} />
            <StatCard label="Learning completed" value={progress.learning_completed} />
            <StatCard label="Learning in progress" value={progress.learning_in_progress} accent="amber" />
            <StatCard label="Active goals" value={progress.goals_active} />
          </div>
          <p className="ci-muted ci-trend">{progress.trend_note}</p>
        </section>
      )}

      <section className="panel section-gap">
        <h2>Career timeline</h2>
        {timeline.length === 0 ? (
          <EmptyState title="No career timeline events" description="Upload a resume, save a match, or complete a learning activity to begin a real timeline." />
        ) : (
          <div className="ci-timeline">
            {timeline.map((event) => (
              <article className="ci-timeline-event" key={event.event_id}>
                <span className="ci-timeline-marker" />
                <div>
                  <strong>{event.title}</strong>
                  <p>{event.description}</p>
                  <small>{event.actor} · {event.occurred_at ? new Date(event.occurred_at).toLocaleString() : "Timestamp unavailable"} · {event.source}</small>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>

      <section className="panel section-gap">
        <h2>Recommended next actions</h2>
        {recommendations.length === 0 ? (
          <EmptyState title="No recommendations" description="No evidence-based action is available from the current student-owned records." />
        ) : (
          <div className="ci-recommendations">
            {recommendations.map((recommendation) => (
              <article className="ci-recommendation" key={recommendation.recommendation_id}>
                <div>
                  <strong>{recommendation.title}</strong>
                  <span className={`ci-priority ci-priority-${recommendation.priority}`}>{recommendation.priority} priority</span>
                </div>
                <p>{recommendation.explanation}</p>
                <p><strong>Next:</strong> {recommendation.suggested_next_step}</p>
                {recommendation.source_record && <small>Source: {recommendation.source_record}</small>}
              </article>
            ))}
          </div>
        )}
      </section>

      <section className="panel section-gap">
        <h2>Career goals</h2>
        <form className="ci-goal-form" onSubmit={createGoal}>
          <label>
            Goal title
            <input value={goalDraft.title} onChange={(event) => setGoalDraft({ ...goalDraft, title: event.target.value })} placeholder="Become a backend developer" />
          </label>
          <label>
            Target role
            <input value={goalDraft.target_role} onChange={(event) => setGoalDraft({ ...goalDraft, target_role: event.target.value })} placeholder="Backend engineer" />
          </label>
          <label>
            Target skill
            <input value={goalDraft.target_skill} onChange={(event) => setGoalDraft({ ...goalDraft, target_skill: event.target.value })} placeholder="PostgreSQL" />
          </label>
          <label>
            Description
            <textarea value={goalDraft.description} onChange={(event) => setGoalDraft({ ...goalDraft, description: event.target.value })} rows={3} />
          </label>
          <button className="btn btn-primary" type="submit" disabled={busy === "goal-create"}>
            {busy === "goal-create" ? "Creating…" : "Create goal"}
          </button>
        </form>

        {goals.length === 0 ? (
          <p className="ci-muted section-gap-sm">No career goals have been created.</p>
        ) : (
          <div className="ci-goals">
            {goals.map((goal) => (
              <article className="ci-goal" key={goal.goal_id}>
                <div>
                  <strong>{goal.title}</strong>
                  <span className={`ci-status ci-status-${goal.status.replaceAll("_", "-")}`}>{goal.status.replaceAll("_", " ")}</span>
                </div>
                {goal.description && <p>{goal.description}</p>}
                {goal.target_role && <p><strong>Target role:</strong> {goal.target_role}</p>}
                {goal.target_skill && <p><strong>Target skill:</strong> {goal.target_skill}</p>}
                <div className="ci-goal-actions">
                  {goal.status !== "completed" && goal.status !== "archived" && (
                    <>
                      <button className="btn btn-secondary" type="button" onClick={() => updateGoal(goal, "in_progress")} disabled={busy === `goal-${goal.goal_id}`}>In progress</button>
                      <button className="btn btn-secondary" type="button" onClick={() => updateGoal(goal, "paused")} disabled={busy === `goal-${goal.goal_id}`}>Pause</button>
                      <button className="btn btn-primary" type="button" onClick={() => completeGoal(goal)} disabled={busy === `goal-${goal.goal_id}`}>Complete</button>
                    </>
                  )}
                  {goal.status !== "archived" && (
                    <button className="btn btn-ghost" type="button" onClick={() => updateGoal(goal, "archived")} disabled={busy === `goal-${goal.goal_id}`}>Archive</button>
                  )}
                </div>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
