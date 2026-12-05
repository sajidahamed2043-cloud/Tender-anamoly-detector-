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

function conformityBadgeClass(label) {
  if (label === "Close Conformity" || label === "Acceptable Conformity") {
    return "badge badge-low";
  }
  if (label === "Marginally Acceptable") {
    return "badge badge-medium";
  }
  return "badge badge-high";
}

function BenfordAuditCard({ benford }) {
  if (!benford || !benford.flagged_bids || !benford.low_risk_bids) return null;

  const flaggedDigits = benford.flagged_bids.digits || [];
  const lowDigits = benford.low_risk_bids.digits || [];
  if (flaggedDigits.length === 0) return null;

  const maxPct = Math.max(
    35,
    ...flaggedDigits.map((d) => Math.max(d.observed_pct, d.expected_pct)),
    ...lowDigits.map((d) => d.observed_pct)
  );

  const W = 560;
  const H = 200;
  const padL = 36;
  const padR = 16;
  const padT = 18;
  const padB = 28;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const groupW = plotW / 9;
  const barW = Math.min(18, groupW * 0.34);

  const toY = (pct) => padT + plotH - (pct / maxPct) * plotH;

  const expectedPoints = flaggedDigits
    .map((d, idx) => {
      const cx = padL + idx * groupW + groupW / 2;
      return `${cx.toFixed(1)},${toY(d.expected_pct).toFixed(1)}`;
    })
    .join(" ");

  const rna = benford.round_number_audit || {};
  const div1k = rna.divisible_by_1000 || {};
  const div10k = rna.divisible_by_10000 || {};

  return (
    <div className="panel" aria-label="Benford's Law & Round-Number Forensic Audit">
      <div className="panel-header-row" style={{ flexWrap: "wrap", gap: "8px" }}>
        <h2>
          Benford&apos;s Law &amp; Round-Number Forensic Audit{" "}
          <span
            className="info-dot"
            title="Benford's Law predicts natural prices start with digit 1 (~30.1%) far more often than 9 (~4.6%). Artificial or fabricated bids often deviate from this curve or cluster on round numbers."
          >
            ?
          </span>
        </h2>
        <div className="benford-header-badges">
          <span className="benford-stat-chip">
            Flagged MAD: <strong>{Number(benford.flagged_bids.mad).toFixed(4)}</strong>{" "}
            <span className={conformityBadgeClass(benford.flagged_bids.conformity)}>
              {benford.flagged_bids.conformity}
            </span>
          </span>
          <span className="benford-stat-chip">
            Low-Risk MAD: <strong>{Number(benford.low_risk_bids.mad).toFixed(4)}</strong>{" "}
            <span className={conformityBadgeClass(benford.low_risk_bids.conformity)}>
              {benford.low_risk_bids.conformity}
            </span>
          </span>
        </div>
      </div>

      <div className="benford-layout">
        <div>
          <svg
            viewBox={`0 0 ${W} ${H}`}
            className="benford-svg"
            role="img"
            aria-label="Benford first-digit distribution comparison"
          >
            {/* Horizontal grid lines */}
            {[0, 10, 20, 30].map((tick) => {
              if (tick > maxPct) return null;
              const y = toY(tick);
              return (
                <g key={tick}>
                  <line
                    x1={padL}
                    y1={y}
                    x2={W - padR}
                    y2={y}
                    stroke="#e2e8f0"
                    strokeWidth="1"
                  />
                  <text
                    x={padL - 5}
                    y={y + 3}
                    textAnchor="end"
                    fontSize="9.5"
                    fill="#64748b"
                  >
                    {tick}%
                  </text>
                </g>
              );
            })}

            {/* Grouped bars per digit 1..9 */}
            {flaggedDigits.map((fd, idx) => {
              const ld = lowDigits[idx] || { observed_pct: 0, count: 0 };
              const cx = padL + idx * groupW + groupW / 2;
              const fH = Math.max(1, (fd.observed_pct / maxPct) * plotH);
              const lH = Math.max(1, (ld.observed_pct / maxPct) * plotH);
              return (
                <g key={fd.digit}>
                  <rect
                    x={cx - barW - 1}
                    y={toY(fd.observed_pct)}
                    width={barW}
                    height={fH}
                    fill="#dc2626"
                    opacity="0.82"
                    rx="2"
                  >
                    <title>
                      {`Digit ${fd.digit} — Flagged Bids: ${fd.observed_pct.toFixed(1)}% (n=${fd.count}, expected ${fd.expected_pct.toFixed(1)}%)`}
                    </title>
                  </rect>
                  <rect
                    x={cx + 1}
                    y={toY(ld.observed_pct)}
                    width={barW}
                    height={lH}
                    fill="#94a3b8"
                    opacity="0.85"
                    rx="2"
                  >
                    <title>
                      {`Digit ${fd.digit} — Low-Risk Bids: ${ld.observed_pct.toFixed(1)}% (n=${ld.count}, expected ${fd.expected_pct.toFixed(1)}%)`}
                    </title>
                  </rect>
                  <text
                    x={cx}
                    y={H - 9}
                    textAnchor="middle"
                    fontSize="11"
                    fontWeight="700"
                    fill="#334155"
                  >
                    {fd.digit}
                  </text>
                </g>
              );
            })}

            {/* Benford theoretical expected curve */}
            <polyline
              fill="none"
              stroke="#0078d4"
              strokeWidth="2.2"
              points={expectedPoints}
            />
            {flaggedDigits.map((d, idx) => {
              const cx = padL + idx * groupW + groupW / 2;
              const cy = toY(d.expected_pct);
              return (
                <circle
                  key={`exp-${d.digit}`}
                  cx={cx}
                  cy={cy}
                  r={3.5}
                  fill="#0078d4"
                  stroke="#ffffff"
                  strokeWidth="1.2"
                >
                  <title>{`Digit ${d.digit} — Benford Expected: ${d.expected_pct.toFixed(1)}%`}</title>
                </circle>
              );
            })}
          </svg>

          <div className="xray-legend" style={{ marginTop: "4px" }}>
            <span>
              <i className="xray-dot" style={{ background: "#dc2626" }} /> Flagged Bids (n=
              {benford.flagged_bids.total_bids})
            </span>
            <span>
              <i className="xray-dot" style={{ background: "#94a3b8" }} /> Low-Risk Bids (n=
              {benford.low_risk_bids.total_bids})
            </span>
            <span>
              <i className="xray-line" style={{ borderTop: "2.5px solid #0078d4" }} />{" "}
              Benford Expected Curve
            </span>
          </div>
        </div>

        <div className="benford-side">
          <div className="benford-round-box">
            <div className="fiscal-callout-title">Round-Number Pricing Audit</div>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Threshold</th>
                  <th className="num">Flagged</th>
                  <th className="num">Low-Risk</th>
                </tr>
              </thead>
              <tbody>
                <tr style={{ cursor: "default" }}>
                  <td>Divisible by 1,000</td>
                  <td className="num" style={{ fontWeight: 700, color: "#b91c1c" }}>
                    {Number(div1k.flagged_pct || 0).toFixed(1)}%
                  </td>
                  <td className="num">{Number(div1k.low_risk_pct || 0).toFixed(1)}%</td>
                </tr>
                <tr style={{ cursor: "default" }}>
                  <td>Divisible by 10,000</td>
                  <td className="num" style={{ fontWeight: 700, color: "#b91c1c" }}>
                    {Number(div10k.flagged_pct || 0).toFixed(1)}%
                  </td>
                  <td className="num">{Number(div10k.low_risk_pct || 0).toFixed(1)}%</td>
                </tr>
              </tbody>
            </table>
            <div className="muted" style={{ fontSize: "11px", marginTop: "6px" }}>
              Chi-square (df=8): Flagged{" "}
              <strong>{Number(benford.flagged_bids.chi_square).toFixed(2)}</strong> ·
              Low-Risk{" "}
              <strong>{Number(benford.low_risk_bids.chi_square).toFixed(2)}</strong>
            </div>
          </div>

          <div className="plain-story-card" style={{ marginTop: "10px" }}>
            <div className="plain-story-eyebrow">Forensic Takeaway</div>
            <div style={{ fontSize: "12.5px", color: "#1e293b", marginTop: "4px" }}>
              {benford.plain_english_interpretation}
            </div>
          </div>
        </div>
      </div>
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

      <BenfordAuditCard benford={analytics.benford_audit} />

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
