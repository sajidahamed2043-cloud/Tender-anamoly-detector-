import React from "react";

function statusBadgeClass(status) {
  if (status === "Escalated") return "badge badge-status-escalated";
  if (status === "Under Review") return "badge badge-status-under-review";
  if (status === "Cleared") return "badge badge-status-cleared";
  return "badge badge-status-unreviewed";
}

export default function VendorDirectory({
  vendorsPage,
  loading,
  filters,
  onFilterChange,
  page,
  onPageChange,
  selectedVendorId,
  selectedVendor,
  vendorLoading,
  onSelectVendor,
  onJumpToTender,
}) {
  const items = vendorsPage?.items || [];
  const total = vendorsPage?.total ?? 0;
  const totalPages = vendorsPage?.total_pages ?? 1;
  const linkedTenders =
    selectedVendor?.recent_tenders || selectedVendor?.flagged_tenders || [];

  return (
    <div className="main-split">
      <div className="panel" aria-label="Vendor Directory">
        <h2>Vendor Directory ({total})</h2>

        <div className="filters-bar">
          <label className="filter-field">
            Search Vendor
            <input
              aria-label="Search Vendor"
              type="text"
              placeholder="ID or company name..."
              value={filters.search}
              onChange={(e) => onFilterChange("search", e.target.value)}
              style={{ width: "170px" }}
            />
          </label>

          <label className="filter-field">
            Sort By
            <select
              aria-label="Sort Vendors By"
              value={`${filters.sort_by}:${filters.order}`}
              onChange={(e) => {
                const [sort_by, order] = e.target.value.split(":");
                onFilterChange("sort_by", sort_by);
                onFilterChange("order", order);
              }}
            >
              <option value="flagged_tenders:desc">Flagged Tenders (High → Low)</option>
              <option value="win_share:desc">Win Share (High → Low)</option>
              <option value="degree:desc">Graph Degree (High → Low)</option>
              <option value="avg_price_gap:desc">Avg Price Gap vs Est. (High → Low)</option>
            </select>
          </label>

          <label
            style={{
              display: "flex",
              alignItems: "center",
              gap: "6px",
              fontSize: "12.5px",
              fontWeight: 600,
              color: "#334155",
              paddingBottom: "5px",
            }}
          >
            <input
              type="checkbox"
              aria-label="Suspicious Vendors Only"
              checked={filters.suspicious_only}
              onChange={(e) => onFilterChange("suspicious_only", e.target.checked)}
            />
            Suspicious Only
          </label>
        </div>

        {loading ? (
          <p className="muted">Loading vendors...</p>
        ) : items.length === 0 ? (
          <p className="muted">No vendors match the current filters.</p>
        ) : (
          <table className="data-table">
            <thead>
              <tr>
                <th>Vendor ID</th>
                <th>Name</th>
                <th>Cluster</th>
                <th>Suspicious</th>
                <th className="num">Flagged Tenders</th>
                <th className="num">Win Share</th>
                <th className="num">Avg Price Gap</th>
              </tr>
            </thead>
            <tbody>
              {items.map((v) => (
                <tr
                  key={v.vendor_id}
                  className={v.vendor_id === selectedVendorId ? "selected-row" : ""}
                  onClick={() => onSelectVendor(v.vendor_id)}
                >
                  <td>
                    <strong>{v.vendor_id}</strong>
                  </td>
                  <td>{v.name}</td>
                  <td>C{v.cluster_id}</td>
                  <td>
                    {v.in_suspicious_cluster ? (
                      <span className="badge badge-susp">Suspicious</span>
                    ) : (
                      <span className="badge badge-low">Normal</span>
                    )}
                  </td>
                  <td className="num">
                    <strong>{v.flagged_tenders_count}</strong> / {v.total_tenders_count}
                  </td>
                  <td className="num">{(v.overall_win_share * 100).toFixed(1)}%</td>
                  <td className="num">
                    {(v.avg_win_price_gap_vs_estimate * 100).toFixed(2)}%
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}

        <div className="pagination">
          <span>
            Page {page} of {totalPages} ({total} vendors)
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

      <div className="panel" aria-label="Vendor Profile & Linked Tenders">
        <h2>Vendor Profile &amp; Linked Tenders</h2>
        {vendorLoading ? (
          <p className="muted">Loading vendor details...</p>
        ) : !selectedVendor ? (
          <p className="muted">
            Select a vendor from the directory to inspect its risk profile and linked tenders.
          </p>
        ) : (
          <>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <strong>
                {selectedVendor.profile.vendor_id} — {selectedVendor.profile.name}
              </strong>
              {selectedVendor.profile.in_suspicious_cluster && (
                <span className="badge badge-high">Suspicious Cluster</span>
              )}
            </div>

            <table className="data-table" style={{ marginTop: "10px" }}>
              <tbody>
                <tr>
                  <td>Cluster</td>
                  <td>
                    Cluster {selectedVendor.profile.cluster_id} (size{" "}
                    {selectedVendor.profile.cluster_size})
                  </td>
                </tr>
                <tr>
                  <td>Overall Win Share</td>
                  <td>
                    {(selectedVendor.profile.overall_win_share * 100).toFixed(1)}% (
                    {selectedVendor.profile.total_wins}/{selectedVendor.profile.total_bids})
                  </td>
                </tr>
                <tr>
                  <td>In-Cluster Win Share</td>
                  <td>
                    {(selectedVendor.profile.cluster_win_share * 100).toFixed(1)}% (
                    {selectedVendor.profile.cluster_wins}/{selectedVendor.profile.cluster_bids})
                  </td>
                </tr>
                <tr>
                  <td>Avg Win Gap vs Estimate</td>
                  <td>
                    {(selectedVendor.profile.avg_win_price_gap_vs_estimate * 100).toFixed(2)}%
                  </td>
                </tr>
                <tr>
                  <td>Graph Degree / Strength</td>
                  <td>
                    {selectedVendor.profile.degree} partners /{" "}
                    {selectedVendor.profile.strength} shared bids
                  </td>
                </tr>
              </tbody>
            </table>

            <div className="evidence-section">
              <h3>Linked Tenders ({linkedTenders.length})</h3>
              {linkedTenders.length === 0 ? (
                <p className="muted">No tenders found for this vendor.</p>
              ) : (
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Tender</th>
                      <th>Risk</th>
                      <th className="num">Score</th>
                      <th className="num">Bid Price</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {linkedTenders.slice(0, 20).map((t) => (
                      <tr key={t.tender_id} onClick={() => onJumpToTender(t.tender_id)}>
                        <td>
                          <button type="button" className="link-btn">
                            {t.tender_id}
                          </button>{" "}
                          {t.is_winner ? "★" : ""}
                        </td>
                        <td>
                          <span className={`badge badge-${t.risk_level.toLowerCase()}`}>
                            {t.risk_level}
                          </span>
                        </td>
                        <td className="num">{t.risk_score.toFixed(1)}</td>
                        <td className="num">
                          {t.bid_price != null
                            ? Number(t.bid_price).toLocaleString(undefined, {
                                maximumFractionDigits: 0,
                              })
                            : "—"}
                        </td>
                        <td>
                          <span className={statusBadgeClass(t.review_status || "Unreviewed")}>
                            {t.review_status || "Unreviewed"}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
