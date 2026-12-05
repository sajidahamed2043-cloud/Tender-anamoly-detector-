import React, { useEffect, useState } from "react";
import { fetchSandboxPresets, runSandboxTender } from "../api";
import AuctionXRay from "./AuctionXRay.jsx";

function formatCurrency(val) {
  return Number(val || 0).toLocaleString(undefined, {
    maximumFractionDigits: 0,
  });
}

export default function RedTeamSandboxModal({ open, onClose }) {
  const [presetsData, setPresetsData] = useState(null);
  const [loadingPresets, setLoadingPresets] = useState(false);
  const [activePresetId, setActivePresetId] = useState("");

  const [department, setDepartment] = useState("Public Works Department");
  const [category, setCategory] = useState("roads");
  const [district, setDistrict] = useState("North District");
  const [estimatedCost, setEstimatedCost] = useState("25000000");
  const [bids, setBids] = useState([]);

  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);

  const applyPreset = (preset) => {
    if (!preset) return;
    setActivePresetId(preset.id);
    setDepartment(preset.department);
    setCategory(preset.category);
    setDistrict(preset.district);
    setEstimatedCost(String(preset.estimated_cost));
    setBids(
      (preset.bids || []).map((b) => ({
        vendor_id: b.vendor_id,
        bid_price: String(b.bid_price),
      }))
    );
    setError("");
    setResult(null);
  };

  useEffect(() => {
    if (!open) return;
    setLoadingPresets(true);
    setError("");
    fetchSandboxPresets()
      .then((data) => {
        setPresetsData(data);
        if (data?.presets?.length > 0) {
          applyPreset(data.presets[0]);
        }
      })
      .catch((err) => setError(`Failed to load presets: ${err.message}`))
      .finally(() => setLoadingPresets(false));
  }, [open]);

  if (!open) return null;

  const presets = presetsData?.presets || [];
  const vendorChoices = presetsData?.vendors || [];
  const activePreset = presets.find((p) => p.id === activePresetId);

  const handleBidChange = (idx, field, value) => {
    setBids((prev) =>
      prev.map((row, i) => (i === idx ? { ...row, [field]: value } : row))
    );
    setError("");
  };

  const handleAddBidder = () => {
    const used = new Set(bids.map((b) => b.vendor_id));
    const nextVendor =
      vendorChoices.find((v) => !used.has(v.vendor_id))?.vendor_id ||
      `VND-CUSTOM-${bids.length + 1}`;
    const baseEst = Number(estimatedCost) || 25000000;
    setBids((prev) => [
      ...prev,
      { vendor_id: nextVendor, bid_price: String(Math.round(baseEst * 1.02)) },
    ]);
    setError("");
  };

  const handleRemoveBidder = (idx) => {
    if (bids.length <= 2) return;
    setBids((prev) => prev.filter((_, i) => i !== idx));
    setError("");
  };

  const handleRunDetection = async (e) => {
    e.preventDefault();
    const estNum = Number(estimatedCost);
    if (!Number.isFinite(estNum) || estNum <= 0) {
      setError("Estimated cost must be greater than 0.");
      return;
    }
    if (bids.length < 2) {
      setError("At least 2 bidders are required.");
      return;
    }
    const parsedBids = [];
    for (const b of bids) {
      const p = Number(b.bid_price);
      if (!b.vendor_id.trim()) {
        setError("Every bidder must have a Vendor ID.");
        return;
      }
      if (!Number.isFinite(p) || p <= 0) {
        setError(`Bid price for ${b.vendor_id} must be greater than 0.`);
        return;
      }
      parsedBids.push({ vendor_id: b.vendor_id.trim(), bid_price: p });
    }

    setRunning(true);
    setError("");
    try {
      const res = await runSandboxTender({
        department,
        category,
        district,
        estimated_cost: estNum,
        bids: parsedBids,
      });
      setResult(res);
    } catch (err) {
      setError(err.message || "Sandbox detection failed.");
    } finally {
      setRunning(false);
    }
  };

  const xrayBids = result
    ? (result.bids || []).map((b) => ({
        bidder_id: b.vendor_id,
        vendor_name: b.vendor_name,
        quoted_price: b.bid_price,
        is_winner: b.is_winner,
        in_suspicious_cluster: b.is_suspicious,
      }))
    : [];

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="modal-card modal-card-wide"
        role="dialog"
        aria-label="Red-Team Collusion Sandbox"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="modal-header">
          <div>
            <h2>Red-Team Collusion Sandbox</h2>
            <p className="muted" style={{ margin: "2px 0 0", fontSize: "12px" }}>
              Test a synthetic tender through the live 3-layer detection pipeline
              (strictly read-only — never mutates live data or reviews).
            </p>
          </div>
          <button type="button" className="btn" onClick={onClose}>
            Close
          </button>
        </div>

        {loadingPresets ? (
          <p className="muted">Loading sandbox presets...</p>
        ) : (
          <form onSubmit={handleRunDetection} className="sandbox-form" noValidate>
            <div className="sandbox-preset-row" aria-label="Sandbox Presets">
              {presets.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  className={`btn sandbox-preset-btn ${
                    activePresetId === p.id ? "active" : ""
                  }`}
                  onClick={() => applyPreset(p)}
                >
                  {p.label}
                </button>
              ))}
            </div>

            {activePreset && (
              <div className="muted" style={{ fontSize: "12px", marginBottom: "8px" }}>
                {activePreset.description}
              </div>
            )}

            <div className="sandbox-meta-grid">
              <label className="filter-field">
                Department
                <select
                  aria-label="Sandbox Department"
                  value={department}
                  onChange={(e) => setDepartment(e.target.value)}
                >
                  {(presetsData?.departments || [department]).map((d) => (
                    <option key={d} value={d}>
                      {d}
                    </option>
                  ))}
                </select>
              </label>
              <label className="filter-field">
                Category
                <select
                  aria-label="Sandbox Category"
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                >
                  {(presetsData?.categories || [category]).map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </label>
              <label className="filter-field">
                District
                <select
                  aria-label="Sandbox District"
                  value={district}
                  onChange={(e) => setDistrict(e.target.value)}
                >
                  {(presetsData?.districts || [district]).map((d) => (
                    <option key={d} value={d}>
                      {d}
                    </option>
                  ))}
                </select>
              </label>
              <label className="filter-field">
                Estimated Cost
                <input
                  type="number"
                  aria-label="Sandbox Estimated Cost"
                  min="1"
                  step="any"
                  value={estimatedCost}
                  onChange={(e) => setEstimatedCost(e.target.value)}
                />
              </label>
            </div>

            <div style={{ marginTop: "8px" }}>
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  marginBottom: "4px",
                }}
              >
                <strong style={{ fontSize: "12.5px" }}>
                  Submitted Bids ({bids.length})
                </strong>
                <button
                  type="button"
                  className="btn"
                  onClick={handleAddBidder}
                  disabled={running}
                >
                  + Add Bidder
                </button>
              </div>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Vendor ID</th>
                    <th>Bid Price</th>
                    <th style={{ width: "70px" }} />
                  </tr>
                </thead>
                <tbody>
                  {bids.map((row, idx) => (
                    <tr key={`${idx}-${row.vendor_id}`} style={{ cursor: "default" }}>
                      <td>
                        <select
                          aria-label={`Bidder ${idx + 1} Vendor`}
                          value={row.vendor_id}
                          onChange={(e) =>
                            handleBidChange(idx, "vendor_id", e.target.value)
                          }
                          style={{ width: "100%" }}
                        >
                          {!vendorChoices.some((v) => v.vendor_id === row.vendor_id) && (
                            <option value={row.vendor_id}>{row.vendor_id}</option>
                          )}
                          {vendorChoices.map((v) => (
                            <option key={v.vendor_id} value={v.vendor_id}>
                              {v.vendor_id} — {v.name}
                              {v.is_suspicious ? ` [Ring C${v.cluster_id}]` : ""}
                            </option>
                          ))}
                        </select>
                      </td>
                      <td>
                        <input
                          type="number"
                          min="1"
                          step="any"
                          aria-label={`Bidder ${idx + 1} Price`}
                          className="sim-input"
                          style={{ width: "140px" }}
                          value={row.bid_price}
                          onChange={(e) =>
                            handleBidChange(idx, "bid_price", e.target.value)
                          }
                        />
                      </td>
                      <td>
                        <button
                          type="button"
                          className="btn"
                          disabled={bids.length <= 2 || running}
                          onClick={() => handleRemoveBidder(idx)}
                        >
                          Remove
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {error && (
              <div className="error-banner" style={{ marginTop: "8px", marginBottom: 0 }}>
                {error}
              </div>
            )}

            <div className="modal-actions" style={{ marginTop: "10px" }}>
              <button
                type="submit"
                className="btn btn-primary"
                disabled={running}
              >
                {running ? "Running 3-Layer Detection..." : "Run Live Detection"}
              </button>
            </div>
          </form>
        )}

        {result && (
          <div className="sandbox-result" aria-label="Sandbox Detection Verdict">
            <div className="panel-header-row" style={{ marginBottom: "8px" }}>
              <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
                <strong>Live Verdict ({result.tender_id})</strong>
                <span
                  className={`badge badge-${result.risk_level.toLowerCase()}`}
                  style={{ fontSize: "12px" }}
                >
                  {result.risk_level} ({result.risk_score.toFixed(1)}/100)
                </span>
              </div>
              <span className="muted" style={{ fontSize: "11.5px" }}>
                Rules: {result.rules_score.toFixed(1)} · ML Anomaly:{" "}
                {result.anomaly_score.toFixed(1)} ({result.anomaly_percentile.toFixed(0)}th pct)
              </span>
            </div>

            <div className="sandbox-verdict-strip">
              <div
                className={`verdict-tile ${
                  result.layer_verdicts.rules_triggered
                    ? "verdict-triggered"
                    : "verdict-clear"
                }`}
              >
                <div className="verdict-label">Layer 1: Rule Screens</div>
                <div className="verdict-status">
                  {result.layer_verdicts.rules_triggered
                    ? `Triggered (${result.flags_triggered.length})`
                    : "Clear"}
                </div>
              </div>
              <div
                className={`verdict-tile ${
                  result.layer_verdicts.ml_outlier
                    ? "verdict-triggered"
                    : "verdict-clear"
                }`}
              >
                <div className="verdict-label">Layer 2: Isolation Forest ML</div>
                <div className="verdict-status">
                  {result.layer_verdicts.ml_outlier ? "Triggered (Outlier)" : "Clear"}
                </div>
              </div>
              <div
                className={`verdict-tile ${
                  result.layer_verdicts.suspicious_ring_members > 0
                    ? "verdict-triggered"
                    : "verdict-clear"
                }`}
              >
                <div className="verdict-label">Layer 3: Network Ring</div>
                <div className="verdict-status">
                  {result.layer_verdicts.suspicious_ring_members > 0
                    ? `Triggered (${result.layer_verdicts.suspicious_ring_members} ring members)`
                    : "Clear"}
                </div>
              </div>
            </div>

            {result.plain_english_summary && (
              <div className="plain-story-card">
                <div className="plain-story-eyebrow">In Plain English</div>
                <div className="plain-story-headline">
                  {result.plain_english_summary.headline}
                </div>
                <ul className="plain-story-list">
                  {(result.plain_english_summary.why_flagged || []).map((line, i) => (
                    <li key={i}>{line}</li>
                  ))}
                </ul>
                <div className="plain-story-action">
                  <strong>Next Step:</strong>{" "}
                  {result.plain_english_summary.recommended_action}
                </div>
              </div>
            )}

            <AuctionXRay
              bids={xrayBids}
              estimatedCost={result.estimated_cost}
              fiscalImpact={result.fiscal_impact}
            />

            {result.fiscal_impact && (
              <div className="fiscal-callout">
                <div className="fiscal-grid">
                  <div className="fiscal-metric">
                    <span className="fiscal-label">Winning Bid</span>
                    <span className="fiscal-val">
                      {formatCurrency(result.fiscal_impact.win_price)}
                    </span>
                  </div>
                  <div className="fiscal-metric">
                    <span className="fiscal-label">Local Baseline</span>
                    <span className="fiscal-val">
                      {formatCurrency(result.fiscal_impact.expected_win_price)}
                    </span>
                  </div>
                  <div className="fiscal-metric">
                    <span className="fiscal-label">Est. Overcharge</span>
                    <span
                      className={`fiscal-val ${
                        result.fiscal_impact.estimated_overcharge > 0
                          ? "fiscal-overcharge"
                          : ""
                      }`}
                    >
                      {formatCurrency(result.fiscal_impact.estimated_overcharge)} (+
                      {Number(result.fiscal_impact.overcharge_pct).toFixed(1)}%)
                    </span>
                  </div>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
