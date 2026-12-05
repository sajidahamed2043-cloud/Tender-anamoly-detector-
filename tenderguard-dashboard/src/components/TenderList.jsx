import React from "react";
import { getExportUrl } from "../api";

function riskBadgeClass(level) {
  if (level === "High") return "badge badge-high";
  if (level === "Medium") return "badge badge-medium";
  return "badge badge-low";
}

function statusBadgeClass(status) {
  if (status === "Escalated") return "badge badge-status-escalated";
  if (status === "Under Review") return "badge badge-status-under-review";
  if (status === "Cleared") return "badge badge-status-cleared";
  return "badge badge-status-unreviewed";
}

function formatCurrency(val) {
  return Number(val || 0).toLocaleString(undefined, {
    maximumFractionDigits: 0,
  });
}

export default function TenderList({
  tendersPage,
  loading,
  departments,
  filters,
  onFilterChange,
  onResetFilters,
  selectedTenderId,
  onSelectTender,
  page,
  onPageChange,
}) {
  const items = tendersPage?.items || [];
  const total = tendersPage?.total ?? 0;
  const totalPages = tendersPage?.total_pages ?? 1;
  const exportHref = getExportUrl(filters.risk_level, filters.review_status);
  const useFeedback = Boolean(filters.use_feedback);
  const fbSummary = tendersPage?.feedback_summary || {
    escalated_count: 0,
    cleared_count: 0,
  };

  return (
    <div className="panel">
      <div className="panel-header-row">
        <h2>Tenders ({total})</h2>
        <div className="panel-header-actions">
          <button
            type="button"
            className={`btn btn-rerank ${useFeedback ? "active" : ""}`}
            aria-pressed={useFeedback}
            onClick={() => onFilterChange("use_feedback", !useFeedback)}
            title="Dynamically re-rank tenders using cosine similarity to Escalated & Cleared auditor reviews"
          >
            <span>
              AI Re-Rank (Auditor Feedback){" "}
              <span
                className="info-dot"
                title="Learns from your Escalated and Cleared reviews using cosine similarity across 13 bidding features to boost similar suspicious tenders and suppress benign ones."
              >
                ?
              </span>
            </span>
            {useFeedback && (
              <span className="feedback-summary-pill">
                {fbSummary.escalated_count} Escalated · {fbSummary.cleared_count} Cleared
              </span>
            )}
          </button>
          <a
            href={exportHref}
            download="tenderguard_audit_report.csv"
            className="btn btn-primary"
          >
            Export Audit CSV{filters.risk_level ? ` (${filters.risk_level})` : ""}
          </a>
        </div>
      </div>

      <div className="filters-bar">
        <label className="filter-field">
          Department
          <select
            aria-label="Department"
            value={filters.department}
            onChange={(e) => onFilterChange("department", e.target.value)}
          >
            <option value="">All Departments</option>
            {departments.map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </select>
        </label>

        <label className="filter-field">
          Risk Level
          <select
            aria-label="Risk Level"
            value={filters.risk_level}
            onChange={(e) => onFilterChange("risk_level", e.target.value)}
          >
            <option value="">All Levels</option>
            <option value="High">High</option>
            <option value="Medium">Medium</option>
            <option value="Low">Low</option>
          </select>
        </label>

        <label className="filter-field">
          Review Status
          <select
            aria-label="Review Status"
            value={filters.review_status}
            onChange={(e) => onFilterChange("review_status", e.target.value)}
          >
            <option value="">All Statuses</option>
            <option value="Unreviewed">Unreviewed</option>
            <option value="Under Review">Under Review</option>
            <option value="Escalated">Escalated</option>
            <option value="Cleared">Cleared</option>
          </select>
        </label>

        <label className="filter-field">
          Vendor ID
          <input
            aria-label="Vendor ID"
            type="text"
            placeholder="e.g. VND-0002"
            value={filters.vendor_id}
            onChange={(e) => onFilterChange("vendor_id", e.target.value)}
            style={{ width: "110px" }}
          />
        </label>

        <label className="filter-field">
          Min Score
          <input
            aria-label="Min Score"
            type="number"
            min="0"
            max="100"
            value={filters.min_score}
            onChange={(e) => onFilterChange("min_score", e.target.value)}
            style={{ width: "74px" }}
          />
        </label>

        <label className="filter-field">
          Sort By
          <select
            aria-label="Sort By"
            value={`${filters.sort_by}:${filters.sort_dir}`}
            onChange={(e) => {
              const [sort_by, sort_dir] = e.target.value.split(":");
              onFilterChange("sort_by", sort_by);
              onFilterChange("sort_dir", sort_dir);
            }}
          >
            <option value="risk_score:desc">Risk Score (High → Low)</option>
            <option value="risk_score:asc">Risk Score (Low → High)</option>
            <option value="estimated_overcharge:desc">Est. Overcharge (Highest)</option>
            <option value="published_date:desc">Published Date (Newest)</option>
            <option value="estimated_cost:desc">Estimated Cost (Highest)</option>
          </select>
        </label>

        <button type="button" className="btn" onClick={onResetFilters}>
          Reset
        </button>
      </div>

      {loading ? (
        <p className="muted">Loading tenders...</p>
      ) : items.length === 0 ? (
        <p className="muted">No tenders match the current filters.</p>
      ) : (
        <table className="data-table">
          <thead>
            <tr>
              <th>Tender ID</th>
              <th>Department</th>
              <th>Category</th>
              <th className="num">Est. Cost</th>
              <th>Risk</th>
              <th className="num">{useFeedback ? "Adj. Score" : "Score"}</th>
              <th>Status</th>
              <th>Flags</th>
            </tr>
          </thead>
          <tbody>
            {items.map((t) => {
              const displayScore = useFeedback
                ? Number(t.adjusted_risk_score ?? t.risk_score)
                : Number(t.risk_score);
              const delta = Number(t.feedback_delta || 0);
              return (
                <tr
                  key={t.tender_id}
                  className={t.tender_id === selectedTenderId ? "selected-row" : ""}
                  onClick={() => onSelectTender(t.tender_id)}
                >
                  <td>
                    <strong>{t.tender_id}</strong>
                  </td>
                  <td>{t.department}</td>
                  <td>{t.category}</td>
                  <td className="num">{formatCurrency(t.estimated_cost)}</td>
                  <td>
                    <span className={riskBadgeClass(t.risk_level)}>
                      {t.risk_level}
                    </span>
                  </td>
                  <td className="num" title={useFeedback ? t.feedback_reason || "" : ""}>
                    <div className="score-cell-stack">
                      <span className="score-main-row">
                        <strong>{displayScore.toFixed(1)}</strong>
                        {useFeedback && delta !== 0 && (
                          <span
                            className={`delta-pill ${
                              delta > 0 ? "delta-pill-pos" : "delta-pill-neg"
                            }`}
                          >
                            {delta > 0 ? `+${delta.toFixed(1)}` : delta.toFixed(1)}
                          </span>
                        )}
                      </span>
                      {useFeedback && t.feedback_reason && (
                        <span className="feedback-reason-sub">{t.feedback_reason}</span>
                      )}
                    </div>
                  </td>
                  <td>
                    <span className={statusBadgeClass(t.review_status || "Unreviewed")}>
                      {t.review_status || "Unreviewed"}
                    </span>
                  </td>
                  <td style={{ fontSize: "11.5px" }}>{t.flags_summary}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}

      <div className="pagination">
        <span>
          Page {page} of {totalPages} ({total} tenders)
        </span>
        <div style={{ display: "flex", gap: "6px" }}>
          <button
            type="button"
            className="btn"
            disabled={page <= 1}
            onClick={() => onPageChange(page - 1)}
          >
            Prev
          </button>
          <button
            type="button"
            className="btn"
            disabled={page >= totalPages}
            onClick={() => onPageChange(page + 1)}
          >
            Next
          </button>
        </div>
      </div>
    </div>
  );
}
