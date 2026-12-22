export default function ScoreRing({ value, label = "Final match" }) {
  const pct = Math.max(0, Math.min(100, Number(value) || 0));

  return (
    <div className="score-ring" style={{ "--pct": pct }} aria-label={`${label}: ${pct}%`}>
      <div>
        <strong>{pct.toFixed(0)}%</strong>
        <span>{label}</span>
      </div>
    </div>
  );
}

export function ScoreBars({ skill, semantic, finalScore }) {
  const rows = [
    { label: "Skill match", value: skill },
    { label: "Semantic", value: semantic },
    { label: "Final score", value: finalScore },
  ];

  return (
    <div className="score-breakdown">
      {rows.map((row) => (
        <div className="bar-row" key={row.label}>
          <span>{row.label}</span>
          <div className="bar-track">
            <div
              className="bar-fill"
              style={{ "--w": `${Math.max(0, Math.min(100, row.value || 0))}%` }}
            />
          </div>
          <strong>{Number(row.value || 0).toFixed(0)}%</strong>
        </div>
      ))}
    </div>
  );
}
