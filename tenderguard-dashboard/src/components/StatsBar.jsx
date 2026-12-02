import React from "react";

export default function StatsBar({ stats }) {
  if (!stats) {
    return null;
  }
  const byLevel = stats.flagged_by_level || { High: 0, Medium: 0, Low: 0 };
  const reviewCounts = stats.review_counts || {
    Unreviewed: 0,
    "Under Review": 0,
    Escalated: 0,
    Cleared: 0,
  };
  const reviewedTotal =
    (reviewCounts["Under Review"] || 0) +
    (reviewCounts.Escalated || 0) +
    (reviewCounts.Cleared || 0);
  const topDept = (stats.top_departments_by_risk || [])[0];
  const flaggedOvercharge = Number(stats.total_flagged_overcharge || 0);

  return (
    <section className="stats-grid" aria-label="Audit Summary Statistics">
      <div className="stat-card">
        <div className="stat-label">Total Tenders</div>
        <div className="stat-value">{stats.total_tenders}</div>
      </div>
      <div className="stat-card">
        <div className="stat-label">High Risk</div>
        <div className="stat-value" style={{ color: "#b91c1c" }}>
          {byLevel.High}
        </div>
      </div>
      <div className="stat-card">
        <div className="stat-label">Medium Risk</div>
        <div className="stat-value" style={{ color: "#b45309" }}>
          {byLevel.Medium}
        </div>
      </div>
      <div className="stat-card">
        <div className="stat-label">Est. Flagged Overcharge</div>
        <div className="stat-value" style={{ color: "#b91c1c", fontSize: "19px" }}>
          {flaggedOvercharge.toLocaleString(undefined, {
            maximumFractionDigits: 0,
          })}
        </div>
      </div>
      <div className="stat-card">
        <div className="stat-label">Escalated / Reviewed</div>
        <div className="stat-value" style={{ fontSize: "19px" }}>
          <span style={{ color: "#b91c1c" }}>{reviewCounts.Escalated || 0}</span>
          <span className="muted" style={{ fontSize: "14px", fontWeight: 500 }}>
            {" "}
            / {reviewedTotal} reviewed
          </span>
        </div>
      </div>
      <div className="stat-card">
        <div className="stat-label">Suspicious Clusters</div>
        <div className="stat-value">{stats.suspicious_clusters_count}</div>
      </div>
      <div className="stat-card">
        <div className="stat-label">Top Dept by High Risk</div>
        <div className="stat-value" style={{ fontSize: "13.5px", marginTop: "6px" }}>
          {topDept
            ? `${topDept.department} (${topDept.high_risk_count} High)`
            : "—"}
        </div>
      </div>
    </section>
  );
}
