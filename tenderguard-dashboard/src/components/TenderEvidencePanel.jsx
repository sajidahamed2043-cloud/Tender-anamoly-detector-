import React, { useEffect, useState } from "react";
import { getDossierUrl, simulateTender, updateTenderReview } from "../api";
import AuctionXRay from "./AuctionXRay.jsx";

const REVIEW_STATUSES = ["Unreviewed", "Under Review", "Escalated", "Cleared"];

function initSimBids(bids) {
  return (bids || []).map((b) => ({
    vendor_id: b.bidder_id,
    vendor_name: b.vendor_name,
    bid_price: String(b.quoted_price),
    drop: false,
  }));
}

export default function TenderEvidencePanel({
  detail,
  loading,
  onSelectVendor,
  onReviewSaved,
}) {
  const [reviewStatus, setReviewStatus] = useState("Unreviewed");
  const [auditorNotes, setAuditorNotes] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveMessage, setSaveMessage] = useState("");
  const [saveError, setSaveError] = useState("");

  // What-If Bid Simulator state
  const [simOpen, setSimOpen] = useState(false);
  const [simBids, setSimBids] = useState([]);
  const [simLoading, setSimLoading] = useState(false);
  const [simError, setSimError] = useState("");
  const [simResult, setSimResult] = useState(null);

  useEffect(() => {
    if (!detail) return;
    const rev = detail.review || detail.tender || {};
    setReviewStatus(rev.review_status || "Unreviewed");
    setAuditorNotes(rev.auditor_notes || "");
    setSaveMessage("");
    setSaveError("");
    setSimBids(initSimBids(detail.bids));
    setSimResult(null);
    setSimError("");
  }, [detail]);

  if (loading) {
    return (
      <div className="panel">
        <h2>Tender Evidence Panel</h2>
        <p className="muted">Loading evidence...</p>
      </div>
    );
  }

  if (!detail) {
    return (
      <div className="panel">
        <h2>Tender Evidence Panel</h2>
        <p className="muted">Select a tender from the table to inspect full evidence.</p>
      </div>
    );
  }

  const {
    tender,
    bids,
    rule_screens,
    anomaly,
    bidder_clusters,
    fiscal_impact,
    plain_english_summary,
  } = detail;

  const handleSaveReview = async (e) => {
    e.preventDefault();
    setSaving(true);
    setSaveMessage("");
    setSaveError("");
    try {
      const updated = await updateTenderReview(tender.tender_id, {
        review_status: reviewStatus,
        auditor_notes: auditorNotes,
      });
      setSaveMessage("Saved");
      if (onReviewSaved) {
        onReviewSaved(updated);
      }
    } catch (err) {
      setSaveError(err.message || "Failed to save review.");
    } finally {
      setSaving(false);
    }
  };

  const handleSimBidChange = (vendorId, field, value) => {
    setSimBids((prev) =>
      prev.map((row) =>
        row.vendor_id === vendorId ? { ...row, [field]: value } : row
      )
    );
    setSimError("");
  };

  const handleResetSimulation = () => {
    setSimBids(initSimBids(bids));
    setSimResult(null);
    setSimError("");
  };

  const handleRunSimulation = async () => {
    const remaining = simBids.filter((r) => !r.drop);
    if (remaining.length < 2) {
      setSimError("At least 2 bids must remain to run a counterfactual simulation.");
      return;
    }
    for (const r of remaining) {
      const val = Number(r.bid_price);
      if (!Number.isFinite(val) || val <= 0) {
        setSimError(`Bid price for ${r.vendor_id} must be greater than 0.`);
        return;
      }
    }
    setSimLoading(true);
    setSimError("");
    try {
      const payload = simBids.map((r) => ({
        vendor_id: r.vendor_id,
        bid_price: r.drop ? null : Number(r.bid_price),
        drop: r.drop,
      }));
      const res = await simulateTender(tender.tender_id, payload);
      setSimResult(res);
    } catch (err) {
      setSimError(err.message || "Simulation failed.");
    } finally {
      setSimLoading(false);
    }
  };

  return (
    <div className="panel" aria-label="Tender Evidence Panel">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
        <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
          <h2 style={{ margin: 0 }}>{tender.tender_id}</h2>
          <span
            className={`badge badge-${tender.risk_level.toLowerCase()}`}
            style={{ fontSize: "12px" }}
          >
            {tender.risk_level} ({tender.risk_score.toFixed(1)}/100)
          </span>
          <span
            className="info-dot"
            title="Risk Score (0–100) combines Domain Rule Screens (55%) and Unsupervised Isolation Forest anomaly score (45%). Higher scores indicate stronger statistical red flags for human review."
          >
            ?
          </span>
        </div>
        <a
          href={getDossierUrl(tender.tender_id)}
          download={`tenderguard_dossier_${tender.tender_id}.html`}
          className="btn btn-primary"
        >
          Export Case Dossier
        </a>
      </div>

      <p className="muted" style={{ margin: "6px 0 0", fontSize: "12.5px" }}>
        {tender.department} · {tender.category} · {tender.district}
        <br />
        Estimated Cost: <strong>{tender.estimated_cost.toLocaleString()}</strong> · Published:{" "}
        {tender.published_date} · Closing: {tender.closing_date}
      </p>

      {plain_english_summary && (
        <div className="plain-story-card" aria-label="In Plain English Summary">
          <div className="plain-story-eyebrow">In Plain English</div>
          <div className="plain-story-headline">{plain_english_summary.headline}</div>
          {plain_english_summary.why_flagged &&
            plain_english_summary.why_flagged.length > 0 && (
              <ul className="plain-story-list">
                {plain_english_summary.why_flagged.map((reason, idx) => (
                  <li key={idx}>{reason}</li>
                ))}
              </ul>
            )}
          <div className="plain-story-action">
            <strong>Next Step:</strong> {plain_english_summary.recommended_action}
          </div>
        </div>
      )}

      <AuctionXRay
        bids={bids}
        estimatedCost={tender.estimated_cost}
        fiscalImpact={fiscal_impact}
      />

      {fiscal_impact && (
        <div className="fiscal-callout" aria-label="Fiscal Impact">
          <div className="fiscal-callout-title">
            Fiscal Impact{" "}
            <span
              className="info-dot"
              title="Est. Overcharge compares the winning bid against the median winning ratio of Low-risk tenders in the same category and district (unsupervised, zero ground-truth labels)."
            >
              ?
            </span>{" "}
            <span className="muted" style={{ fontWeight: 400 }}>
              (Baseline: {fiscal_impact.baseline_scope}, {fiscal_impact.baseline_ratio.toFixed(3)}x)
            </span>
          </div>
          <div className="fiscal-grid">
            <div className="fiscal-metric">
              <span className="fiscal-label">Winning Bid</span>
              <span className="fiscal-val">
                {Number(fiscal_impact.win_price).toLocaleString(undefined, {
                  maximumFractionDigits: 0,
                })}
              </span>
            </div>
            <div className="fiscal-metric">
              <span className="fiscal-label">Competitive Baseline</span>
              <span className="fiscal-val">
                {Number(fiscal_impact.expected_win_price).toLocaleString(undefined, {
                  maximumFractionDigits: 0,
                })}
              </span>
            </div>
            <div className="fiscal-metric">
              <span className="fiscal-label">Est. Overcharge</span>
              <span
                className={`fiscal-val ${
                  fiscal_impact.estimated_overcharge > 0 ? "fiscal-overcharge" : ""
                }`}
              >
                {Number(fiscal_impact.estimated_overcharge).toLocaleString(undefined, {
                  maximumFractionDigits: 0,
                })}{" "}
                (+{Number(fiscal_impact.overcharge_pct).toFixed(1)}%)
              </span>
            </div>
          </div>
        </div>
      )}

      <div className="evidence-section">
        <h3>Auditor Review</h3>
        <form className="review-form" onSubmit={handleSaveReview}>
          <label className="filter-field">
            Review Decision
            <select
              aria-label="Auditor Review Status"
              value={reviewStatus}
              onChange={(e) => {
                setReviewStatus(e.target.value);
                setSaveMessage("");
              }}
              disabled={saving}
            >
              {REVIEW_STATUSES.map((st) => (
                <option key={st} value={st}>
                  {st}
                </option>
              ))}
            </select>
          </label>
          <label className="filter-field">
            Auditor Notes
            <textarea
              aria-label="Auditor Notes"
              rows={2}
              placeholder="Record triage rationale or follow-up action..."
              value={auditorNotes}
              onChange={(e) => {
                setAuditorNotes(e.target.value);
                setSaveMessage("");
              }}
              disabled={saving}
            />
          </label>
          <div className="review-actions">
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? "Saving..." : "Save Review"}
            </button>
            {saveMessage && <span className="saved-msg">{saveMessage}</span>}
            {saveError && (
              <span style={{ color: "#b91c1c", fontSize: "12px" }}>{saveError}</span>
            )}
          </div>
        </form>
      </div>

      <div className="evidence-section">
        <h3>Bids ({bids.length})</h3>
        <table className="data-table">
          <thead>
            <tr>
              <th>Rank</th>
              <th>Vendor</th>
              <th>Quoted Price</th>
              <th>Cluster</th>
            </tr>
          </thead>
          <tbody>
            {bids.map((b) => (
              <tr key={b.bidder_id}>
                <td>
                  {b.rank} {b.is_winner ? "★" : ""}
                </td>
                <td>
                  <button
                    type="button"
                    className="link-btn"
                    onClick={() => onSelectVendor(b.bidder_id)}
                  >
                    {b.bidder_id}
                  </button>{" "}
                  <span className="muted">({b.vendor_name})</span>
                </td>
                <td>{b.quoted_price.toLocaleString(undefined, { minimumFractionDigits: 2 })}</td>
                <td>
                  C{b.cluster_id}{" "}
                  {b.in_suspicious_cluster && (
                    <span className="badge badge-susp">Suspicious</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="evidence-section">
        <div className="sim-header-row">
          <button
            type="button"
            className="btn sim-toggle-btn"
            aria-expanded={simOpen}
            onClick={() => setSimOpen((open) => !open)}
          >
            <span>
              {simOpen ? "▾" : "▸"} What-If Bid Simulator{" "}
              <span
                className="info-dot"
                title="Test what happens to the Risk Score and red flags if a suspected cover bidder is dropped or a bid price changes. Read-only: never alters live data."
              >
                ?
              </span>
            </span>
            <span className="muted" style={{ fontSize: "11px", fontWeight: 400 }}>
              Counterfactual check (read-only)
            </span>
          </button>
        </div>

        {simOpen && (
          <div className="sim-container">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Vendor</th>
                  <th>Bid Price</th>
                  <th style={{ textAlign: "center" }}>Drop</th>
                </tr>
              </thead>
              <tbody>
                {simBids.map((row) => (
                  <tr
                    key={row.vendor_id}
                    style={row.drop ? { opacity: 0.55 } : undefined}
                  >
                    <td>
                      <strong>{row.vendor_id}</strong>{" "}
                      <span className="muted">({row.vendor_name})</span>
                    </td>
                    <td>
                      <input
                        type="number"
                        step="0.01"
                        min="0.01"
                        aria-label={`Simulated price for ${row.vendor_id}`}
                        className="sim-input"
                        value={row.bid_price}
                        disabled={row.drop || simLoading}
                        onChange={(e) =>
                          handleSimBidChange(row.vendor_id, "bid_price", e.target.value)
                        }
                      />
                    </td>
                    <td style={{ textAlign: "center" }}>
                      <input
                        type="checkbox"
                        aria-label={`Drop ${row.vendor_id}`}
                        checked={row.drop}
                        disabled={simLoading}
                        onChange={(e) =>
                          handleSimBidChange(row.vendor_id, "drop", e.target.checked)
                        }
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>

            <div className="review-actions" style={{ marginTop: "8px" }}>
              <button
                type="button"
                className="btn btn-primary"
                disabled={simLoading}
                onClick={handleRunSimulation}
              >
                {simLoading ? "Simulating..." : "Run Simulation"}
              </button>
              <button
                type="button"
                className="btn"
                disabled={simLoading}
                onClick={handleResetSimulation}
              >
                Reset
              </button>
              {simError && (
                <span style={{ color: "#b91c1c", fontSize: "12px" }}>{simError}</span>
              )}
            </div>

            {simResult && (
              <div className="sim-banner" aria-label="Simulation Comparison">
                <div className="sim-compare-row">
                  <span>
                    <strong>Original:</strong>{" "}
                    {simResult.original.risk_score.toFixed(1)}{" "}
                    <span
                      className={`badge badge-${simResult.original.risk_level.toLowerCase()}`}
                    >
                      {simResult.original.risk_level}
                    </span>
                  </span>
                  <span className="sim-arrow">→</span>
                  <span>
                    <strong>Simulated:</strong>{" "}
                    {simResult.simulated.risk_score.toFixed(1)}{" "}
                    <span
                      className={`badge badge-${simResult.simulated.risk_level.toLowerCase()}`}
                    >
                      {simResult.simulated.risk_level}
                    </span>
                  </span>
                  <span
                    className={`delta-pill ${
                      simResult.delta.risk_score_delta > 0
                        ? "delta-pill-pos"
                        : simResult.delta.risk_score_delta < 0
                        ? "delta-pill-neg"
                        : "delta-pill-neutral"
                    }`}
                  >
                    {simResult.delta.risk_score_delta > 0
                      ? `+${simResult.delta.risk_score_delta.toFixed(1)}`
                      : simResult.delta.risk_score_delta.toFixed(1)}
                  </span>
                </div>

                {(simResult.delta.flags_removed.length > 0 ||
                  simResult.delta.flags_added.length > 0) && (
                  <div className="sim-flags-row">
                    {simResult.delta.flags_removed.map((f) => (
                      <span key={`rem-${f}`} className="sim-flag-pill sim-flag-cleared">
                        Cleared: {f}
                      </span>
                    ))}
                    {simResult.delta.flags_added.map((f) => (
                      <span key={`add-${f}`} className="sim-flag-pill sim-flag-added">
                        Added: {f}
                      </span>
                    ))}
                  </div>
                )}

                <p className="sim-summary">{simResult.summary}</p>
              </div>
            )}
          </div>
        )}
      </div>

      <div className="evidence-section">
        <h3>Rule Screens</h3>
        {rule_screens.map((s) => (
          <div
            key={s.screen}
            className={`reason-box ${s.flagged ? "fired" : ""}`}
          >
            <strong>{s.screen}</strong> —{" "}
            {s.flagged ? "FLAGGED" : "Clear"} (score {s.score.toFixed(2)})
            {s.reason && <div style={{ marginTop: "3px" }}>{s.reason}</div>}
          </div>
        ))}
      </div>

      <div className="evidence-section">
        <h3>Isolation Forest Anomaly</h3>
        <div className={`reason-box ${anomaly.is_anomaly ? "fired" : ""}`}>
          Score: <strong>{anomaly.anomaly_score.toFixed(1)}/100</strong> (
          {anomaly.anomaly_percentile.toFixed(0)}th percentile) —{" "}
          {anomaly.is_anomaly ? "ANOMALY" : "Normal"}
          <div style={{ marginTop: "4px" }}>
            Top drivers: <code>{anomaly.top_anomaly_features}</code>
          </div>
        </div>
      </div>

      <div className="evidence-section">
        <h3>Bidder Cluster Membership</h3>
        {bidder_clusters.map((c) => (
          <div
            key={c.cluster_id}
            className={`reason-box ${c.is_suspicious ? "fired" : ""}`}
          >
            <strong>Cluster {c.cluster_id}</strong>{" "}
            {c.is_suspicious ? "(SUSPICIOUS RING)" : "(Background)"} —{" "}
            {c.bidders_in_tender.length} of {c.cluster_size} members in this tender
            (avg shared tenders: {c.avg_edge_weight.toFixed(1)}, density:{" "}
            {c.internal_density.toFixed(2)})
          </div>
        ))}
      </div>
    </div>
  );
}
