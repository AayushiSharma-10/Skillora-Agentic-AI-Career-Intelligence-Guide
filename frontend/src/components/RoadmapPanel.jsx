export default function RoadmapPanel({ roadmap }) {
  if (!roadmap) return null;

  return (
    <section className="panel" style={{ marginTop: "1.1rem" }}>
      <h2>Learning roadmap</h2>
      <p className="lede">{roadmap.summary}</p>

      {roadmap.estimated_timeline_weeks ? (
        <div className="metric" style={{ marginBottom: "1rem" }}>
          <div className="label">Estimated timeline</div>
          <div className="value">{roadmap.estimated_timeline_weeks}+ weeks</div>
          <div className="hint">Phased plan for {roadmap.target_role}</div>
        </div>
      ) : null}

      {(roadmap.phases || []).map((phase) => (
        <div className="roadmap-phase" key={phase.phase}>
          <div className="roadmap-phase-head">
            <strong>
              Phase {phase.phase}: {phase.title}
            </strong>
            <span className="chip">{phase.duration}</span>
          </div>
          <p>{phase.focus}</p>
          {phase.skills?.length ? (
            <div className="chip-row" style={{ margin: "0.55rem 0" }}>
              {phase.skills.map((skill) => (
                <span className="chip chip-missing" key={skill}>
                  {skill}
                </span>
              ))}
            </div>
          ) : null}
          <ul className="roadmap-list">
            {(phase.actions || []).map((action) => (
              <li key={action}>{action}</li>
            ))}
          </ul>
        </div>
      ))}

      {(roadmap.improvement_areas || []).length > 0 && (
        <>
          <h3 style={{ marginTop: "1.2rem", marginBottom: "0.5rem" }}>Areas to improve</h3>
          {(roadmap.improvement_areas || []).map((area) => (
            <div className="rec" key={area.area}>
              <div className="rec-top">
                <strong>{area.area}</strong>
              </div>
              <p>{area.reason}</p>
              <ul className="roadmap-list">
                {(area.actions || []).map((action) => (
                  <li key={action}>{action}</li>
                ))}
              </ul>
            </div>
          ))}
        </>
      )}

      {(roadmap.next_steps || []).length > 0 && (
        <>
          <h3 style={{ marginTop: "1.2rem", marginBottom: "0.5rem" }}>Next steps</h3>
          <ul className="roadmap-list">
            {roadmap.next_steps.map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
