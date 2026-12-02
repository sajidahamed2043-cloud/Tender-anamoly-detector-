import React, { useEffect, useState } from "react";
import { getDossierUrl, updateTenderReview } from "../api";

const REVIEW_STATUSES = ["Unreviewed", "Under Review", "Escalated", "Cleared"];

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

  useEffect(() => {
    if (!detail) return;
    const rev = detail.review || detail.tender || {};
    setReviewStatus(rev.review_status || "Unreviewed");
    setAuditorNotes(rev.auditor_notes || "");
    setSaveMessage("");
    setSaveError("");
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

  const { tender, bids, rule_screens, anomaly, bidder_clusters } = detail;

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
