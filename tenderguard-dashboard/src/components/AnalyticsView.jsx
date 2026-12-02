import React from "react";

function formatCurrency(val) {
  return Number(val || 0).toLocaleString(undefined, {
    maximumFractionDigits: 0,
  });
}

function BreakdownTable({ title, keyField, keyLabel, rows }) {
  return (
    <div className="panel">
      <h2>{title}</h2>
      {!rows || rows.length === 0 ? (
        <p className="muted">No data available.</p>
      ) : (
        <table className="data-table">
          <thead>
            <tr>
              <th>{keyLabel}</th>
              <th className="num">Total</th>
              <th className="num">High</th>
              <th className="num">Medium</th>
              <th className="num">Flagged %</th>
              <th className="num">Flagged Spend</th>
              <th className="num">Est. Overcharge</th>
              <th className="num">Avg Score</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r[keyField]} style={{ cursor: "default" }}>
                <td>
                  <strong>{r[keyField]}</strong>
                </td>
                <td className="num">{r.total_tenders}</td>
                <td className="num" style={{ color: "#b91c1c", fontWeight: 600 }}>
                  {r.high_risk_count}
                </td>
                <td className="num" style={{ color: "#b45309", fontWeight: 600 }}>
                  {r.medium_risk_count}
                </td>
                <td className="num">{(r.flagged_rate * 100).toFixed(1)}%</td>
                <td className="num">{formatCurrency(r.flagged_spend)}</td>
                <td className="num" style={{ color: "#b91c1c", fontWeight: 600 }}>
                  {formatCurrency(r.estimated_overcharge)}
                </td>
                <td className="num">{r.avg_risk_score.toFixed(1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

export default function AnalyticsView({ analytics, loading }) {
  if (loading && !analytics) {
    return (
      <div className="panel">
        <h2>Audit Analytics</h2>
        <p className="muted">Loading macro-level analytics...</p>
      </div>
    );
  }

  if (!analytics) {
    return (
      <div className="panel">
        <h2>Audit Analytics</h2>
        <p className="muted">Analytics data unavailable.</p>
      </div>
    );
  }

  const histogram = analytics.score_distribution || [];
  const maxBin = Math.max(1, ...histogram.map((b) => b.count));

  const triggers = Object.entries(analytics.rule_trigger_counts || {}).sort(
    (a, b) => b[1] - a[1]
  );
  const maxTrigger = Math.max(1, ...triggers.map(([, cnt]) => cnt));

  return (
    <div className="analytics-stack" aria-label="Audit Analytics">
      <div className="analytics-two-col">
        <div className="panel">
          <h2>Risk Score Distribution (0–100)</h2>
          <div className="bar-chart">
            {histogram.map((bin) => {
              const pct = (bin.count / maxBin) * 100;
              const lo = Number(bin.bucket.split("-")[0]);
              const barColor =
                lo >= 40 ? "#dc2626" : lo >= 30 ? "#d97706" : "#0078d4";
              return (
                <div key={bin.bucket} className="bar-row">
                  <span className="bar-label">{bin.bucket}</span>
                  <div className="bar-track">
                    <div
                      className="bar-fill"
                      style={{ width: `${pct}%`, background: barColor }}
                    />
                  </div>
                  <span className="bar-value">{bin.count}</span>
                </div>
              );
            })}
          </div>
        </div>

        <div className="panel">
          <h2>Rule Screen Triggers (Module 2)</h2>
          <div className="bar-chart">
            {triggers.map(([name, count]) => {
              const pct = (count / maxTrigger) * 100;
              return (
                <div key={name} className="bar-row">
                  <span className="bar-label bar-label-wide">{name}</span>
                  <div className="bar-track">
                    <div
                      className="bar-fill"
                      style={{ width: `${pct}%`, background: "#0078d4" }}
                    />
                  </div>
                  <span className="bar-value">{count}</span>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      <BreakdownTable
        title="Department Risk Breakdown"
        keyField="department"
        keyLabel="Department"
        rows={analytics.by_department}
      />

      <div className="analytics-two-col">
        <BreakdownTable
          title="Category Risk Breakdown"
          keyField="category"
          keyLabel="Category"
          rows={analytics.by_category}
        />
        <BreakdownTable
          title="District Risk Breakdown"
          keyField="district"
          keyLabel="District"
          rows={analytics.by_district}
        />
      </div>
    </div>
  );
}
