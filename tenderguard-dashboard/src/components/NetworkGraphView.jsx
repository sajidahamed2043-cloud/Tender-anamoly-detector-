import React, { useEffect, useMemo, useRef, useState } from "react";
import cytoscape from "cytoscape";

const CLUSTER_COLORS = [
  "#dc2626",
  "#ea580c",
  "#d97706",
  "#7c3aed",
  "#2563eb",
  "#0891b2",
  "#059669",
  "#6b7280",
];

const VENDOR_PILL_STYLES = [
  { bg: "#dbeafe", fg: "#1d4ed8", border: "#93c5fd" },
  { bg: "#fce7f3", fg: "#be185d", border: "#f9a8d4" },
  { bg: "#dcfce7", fg: "#15803d", border: "#86efac" },
  { bg: "#fef3c7", fg: "#b45309", border: "#fcd34d" },
  { bg: "#ede9fe", fg: "#6d28d9", border: "#c4b5fd" },
  { bg: "#cffafe", fg: "#0e7490", border: "#67e8f9" },
  { bg: "#ffedd5", fg: "#c2410c", border: "#fdba74" },
  { bg: "#fee2e2", fg: "#b91c1c", border: "#fca5a5" },
];

function colorForCluster(clusterId) {
  return CLUSTER_COLORS[Math.abs(Number(clusterId || 0)) % CLUSTER_COLORS.length];
}

function formatCurrency(val) {
  return Number(val || 0).toLocaleString(undefined, {
    maximumFractionDigits: 0,
  });
}

export default function NetworkGraphView({
  graphData,
  loading,
  suspiciousOnly,
  onToggleSuspiciousOnly,
  minWeight,
  onChangeMinWeight,
  upToPeriod,
  onChangeUpToPeriod,
  ringsTimeline,
  ringsTimelineLoading,
  selectedVendor,
  vendorLoading,
  onSelectVendor,
  onClearVendor,
  onJumpToTender,
}) {
  const containerRef = useRef(null);
  const cyRef = useRef(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [selectedClusterId, setSelectedClusterId] = useState(null);

  const availablePeriods = useMemo(
    () => graphData?.available_periods || ringsTimeline?.available_periods || [],
    [graphData, ringsTimeline]
  );

  const sliderMax = availablePeriods.length;
  const sliderValue = useMemo(() => {
    if (!upToPeriod || availablePeriods.length === 0) return sliderMax;
    const idx = availablePeriods.indexOf(upToPeriod);
    return idx >= 0 ? idx : sliderMax;
  }, [upToPeriod, availablePeriods, sliderMax]);

  // Auto-advance quarter-by-quarter when Play is active
  useEffect(() => {
    if (!isPlaying || availablePeriods.length === 0) return;
    const timer = setInterval(() => {
      onChangeUpToPeriod((prev) => {
        if (!prev) return availablePeriods[0];
        const idx = availablePeriods.indexOf(prev);
        if (idx < 0 || idx >= availablePeriods.length - 1) {
          setIsPlaying(false);
          return availablePeriods[availablePeriods.length - 1];
        }
        return availablePeriods[idx + 1];
      });
    }, 900);
    return () => clearInterval(timer);
  }, [isPlaying, availablePeriods, onChangeUpToPeriod]);

  const clusters = useMemo(() => ringsTimeline?.clusters || [], [ringsTimeline]);

  useEffect(() => {
    if (clusters.length === 0) {
      setSelectedClusterId(null);
      return;
    }
    const exists = clusters.some((c) => c.cluster_id === selectedClusterId);
    if (!exists) {
      setSelectedClusterId(clusters[0].cluster_id);
    }
  }, [clusters, selectedClusterId]);

  const activeCluster = useMemo(
    () => clusters.find((c) => c.cluster_id === selectedClusterId) || clusters[0] || null,
    [clusters, selectedClusterId]
  );

  const vendorColorMap = useMemo(() => {
    const map = {};
    if (!activeCluster) return map;
    const orderedIds = [
      ...(activeCluster.members || []).map((m) => m.vendor_id),
      ...(activeCluster.events || []).map((e) => e.winner_vendor_id),
    ];
    let nextIdx = 0;
    orderedIds.forEach((vid) => {
      if (vid && !map[vid]) {
        map[vid] = VENDOR_PILL_STYLES[nextIdx % VENDOR_PILL_STYLES.length];
        nextIdx += 1;
      }
    });
    return map;
  }, [activeCluster]);

  const handleTogglePlay = () => {
    if (availablePeriods.length === 0) return;
    if (isPlaying) {
      setIsPlaying(false);
      return;
    }
    if (!upToPeriod || upToPeriod === availablePeriods[availablePeriods.length - 1]) {
      onChangeUpToPeriod(availablePeriods[0]);
    }
    setIsPlaying(true);
  };

  const handleSliderChange = (e) => {
    const val = Number(e.target.value);
    setIsPlaying(false);
    if (val >= availablePeriods.length) {
      onChangeUpToPeriod(null);
    } else {
      onChangeUpToPeriod(availablePeriods[val]);
    }
  };

  const handleFitView = () => {
    if (cyRef.current) {
      cyRef.current.fit(undefined, 28);
    }
  };

  const handleResetSelection = () => {
    if (cyRef.current) {
      cyRef.current.elements().unselect();
    }
    if (onClearVendor) {
      onClearVendor();
    }
  };

  useEffect(() => {
    if (!containerRef.current || !graphData) return;

    const elements = [
      ...(graphData.nodes || []).map((n) => ({
        data: {
          id: String(n.id),
          label: String(n.id),
          name: n.name || n.id,
          cluster_id: n.cluster_id ?? 0,
          is_suspicious: Boolean(n.is_suspicious),
          color: colorForCluster(n.cluster_id),
        },
      })),
      ...(graphData.links || []).map((e, idx) => ({
        data: {
          id: `e-${idx}-${e.source}-${e.target}`,
          source: String(e.source),
          target: String(e.target),
          weight: Number(e.weight || 1),
          is_suspicious_edge: Boolean(e.is_suspicious_edge),
        },
      })),
    ];

    if (cyRef.current) {
      cyRef.current.destroy();
    }

    const cy = cytoscape({
      container: containerRef.current,
      elements,
      style: [
        {
          selector: "node",
          style: {
            label: "data(label)",
            "font-size": "10px",
            "background-color": "data(color)",
            color: "#111827",
            "text-valign": "bottom",
            "text-margin-y": 4,
            width: 24,
            height: 24,
          },
        },
        {
          selector: "node[?is_suspicious]",
          style: {
            "border-width": 3,
            "border-color": "#991b1b",
            width: 30,
            height: 30,
            "font-weight": "bold",
          },
        },
        {
          selector: "edge",
          style: {
            width: "mapData(weight, 1, 20, 1, 6)",
            "line-color": "#cbd5e1",
            opacity: 0.65,
          },
        },
        {
          selector: "edge[?is_suspicious_edge]",
          style: {
            "line-color": "#ef4444",
            opacity: 0.9,
          },
        },
      ],
      layout: {
        name: "cose",
        animate: false,
        nodeRepulsion: 6000,
        idealEdgeLength: 90,
      },
    });

    cy.on("tap", "node", (evt) => {
      const vid = evt.target.id();
      onSelectVendor(vid);
    });

    cyRef.current = cy;
    return () => {
      if (cyRef.current) {
        cyRef.current.destroy();
        cyRef.current = null;
      }
    };
  }, [graphData, onSelectVendor]);

  const nodeCount = graphData?.nodes?.length ?? 0;
  const edgeCount = graphData?.links?.length ?? 0;
  const periodSummary = graphData?.period_summary || {
    up_to_period: upToPeriod,
    tenders_count: 0,
    active_nodes: nodeCount,
    active_edges: edgeCount,
  };
  const periodLabel = periodSummary.up_to_period
    ? `Up to ${periodSummary.up_to_period}`
    : "All Time";

  return (
    <div className="main-split">
      <div style={{ display: "flex", flexDirection: "column", gap: "14px" }}>
        <div className="panel">
          <h2>Co-Bidding Vendor Network</h2>
          <div className="graph-controls">
            <label style={{ display: "flex", alignItems: "center", gap: "6px" }}>
              <input
                type="checkbox"
                checked={suspiciousOnly}
                onChange={(e) => onToggleSuspiciousOnly(e.target.checked)}
              />
              Suspicious clusters only (recommended for readability)
            </label>

            {!suspiciousOnly && (
              <label style={{ display: "flex", alignItems: "center", gap: "6px" }}>
                Min shared tenders:
                <input
                  type="number"
                  min="1"
                  max="20"
                  value={minWeight}
                  onChange={(e) => onChangeMinWeight(Number(e.target.value) || 1)}
                  style={{ width: "60px", padding: "3px 6px" }}
                />
              </label>
            )}

            <button type="button" className="btn" onClick={handleFitView}>
              Fit View
            </button>
            <button type="button" className="btn" onClick={handleResetSelection}>
              Reset Selection
            </button>

            <span className="muted" style={{ marginLeft: "auto" }}>
              Showing {nodeCount} vendors, {edgeCount} co-bidding edges
            </span>
          </div>

          {availablePeriods.length > 0 && (
            <div className="temporal-bar" aria-label="Temporal Ring Replay">
              <button
                type="button"
                className={`btn ${isPlaying ? "btn-primary" : ""}`}
                onClick={handleTogglePlay}
              >
                {isPlaying ? "Pause" : "Play"}
              </button>
              <label className="temporal-slider-wrap">
                <span className="temporal-slider-label">Replay Quarter:</span>
                <input
                  type="range"
                  aria-label="Replay Quarter Slider"
                  className="temporal-slider"
                  min={0}
                  max={sliderMax}
                  step={1}
                  value={sliderValue}
                  onChange={handleSliderChange}
                />
              </label>
              <button
                type="button"
                className="btn"
                disabled={!upToPeriod}
                onClick={() => {
                  setIsPlaying(false);
                  onChangeUpToPeriod(null);
                }}
              >
                All Time
              </button>
              <span className="temporal-pill">
                {periodLabel} · {periodSummary.tenders_count} tenders ·{" "}
                {periodSummary.active_edges} edges
              </span>
            </div>
          )}

          {loading ? (
            <p className="muted">Loading network graph...</p>
          ) : (
            <div
              ref={containerRef}
              className="graph-canvas"
              aria-label="Co-Bidding Network Graph"
            />
          )}
        </div>

        <div className="panel" aria-label="Suspicious Ring Win-Rotation Timeline">
          <div className="panel-header-row">
            <h2>Suspicious Ring Win-Rotation Timeline</h2>
            {activeCluster && (
              <span className="muted" style={{ fontSize: "12px" }}>
                {activeCluster.total_ring_tenders} co-bid tenders · Est. Overcharge:{" "}
                <strong style={{ color: "#b91c1c" }}>
                  {formatCurrency(activeCluster.total_estimated_overcharge)}
                </strong>
              </span>
            )}
          </div>

          {ringsTimelineLoading && !ringsTimeline ? (
            <p className="muted">Loading ring win-rotation timelines...</p>
          ) : clusters.length === 0 ? (
            <p className="muted">No suspicious clusters detected in the current dataset.</p>
          ) : (
            <>
              <div className="cluster-tabs" role="tablist" aria-label="Suspicious Clusters">
                {clusters.map((c) => (
                  <button
                    key={c.cluster_id}
                    type="button"
                    role="tab"
                    aria-selected={activeCluster?.cluster_id === c.cluster_id}
                    className={`btn cluster-tab-btn ${
                      activeCluster?.cluster_id === c.cluster_id ? "active" : ""
                    }`}
                    onClick={() => setSelectedClusterId(c.cluster_id)}
                  >
                    Cluster C{c.cluster_id} ({c.member_count} vendors ·{" "}
                    {c.total_ring_tenders} tenders)
                  </button>
                ))}
              </div>

              {activeCluster && (
                <>
                  <div className="member-chips">
                    {(activeCluster.members || []).map((m) => {
                      const st = vendorColorMap[m.vendor_id] || VENDOR_PILL_STYLES[0];
                      return (
                        <span
                          key={m.vendor_id}
                          className="winner-pill"
                          style={{
                            background: st.bg,
                            color: st.fg,
                            borderColor: st.border,
                          }}
                        >
                          {m.vendor_id} ({m.total_wins_in_ring} wins)
                        </span>
                      );
                    })}
                  </div>

                  {activeCluster.events.length === 0 ? (
                    <p className="muted">No co-bid tenders recorded for this cluster.</p>
                  ) : (
                    <table className="data-table" style={{ marginTop: "8px" }}>
                      <thead>
                        <tr>
                          <th>Date</th>
                          <th>Tender ID</th>
                          <th>Winner</th>
                          <th className="num">Ring Bidders</th>
                          <th>Risk</th>
                          <th className="num">Est. Overcharge</th>
                        </tr>
                      </thead>
                      <tbody>
                        {activeCluster.events.map((ev) => {
                          const st =
                            vendorColorMap[ev.winner_vendor_id] || VENDOR_PILL_STYLES[0];
                          return (
                            <tr
                              key={ev.tender_id}
                              onClick={() => onJumpToTender(ev.tender_id)}
                            >
                              <td style={{ whiteSpace: "nowrap" }}>
                                {ev.published_date}{" "}
                                <span className="muted">({ev.quarter})</span>
                              </td>
                              <td>
                                <button
                                  type="button"
                                  className="link-btn"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    onJumpToTender(ev.tender_id);
                                  }}
                                >
                                  {ev.tender_id}
                                </button>
                              </td>
                              <td>
                                <span
                                  className="winner-pill"
                                  style={{
                                    background: st.bg,
                                    color: st.fg,
                                    borderColor: st.border,
                                  }}
                                  title={ev.winner_name}
                                >
                                  {ev.winner_vendor_id}
                                </span>
                              </td>
                              <td className="num">{ev.ring_bidders_count}</td>
                              <td>
                                <span
                                  className={`badge badge-${ev.risk_level.toLowerCase()}`}
                                >
                                  {ev.risk_level}
                                </span>
                              </td>
                              <td className="num" style={{ fontWeight: 600 }}>
                                {formatCurrency(ev.estimated_overcharge)}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  )}
                </>
              )}
            </>
          )}
        </div>
      </div>

      <div className="panel" aria-label="Vendor Risk Profile">
        <h2>Vendor Risk Profile</h2>
        {vendorLoading ? (
          <p className="muted">Loading vendor profile...</p>
        ) : !selectedVendor ? (
          <p className="muted">
            Click any vendor node in the graph (or vendor ID in an evidence panel) to inspect its profile.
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
                    {selectedVendor.profile.strength} total shared bids
                  </td>
                </tr>
              </tbody>
            </table>

            <div className="evidence-section">
              <h3>Flagged Tenders ({selectedVendor.flagged_tenders.length})</h3>
              {selectedVendor.flagged_tenders.length === 0 ? (
                <p className="muted">No Medium/High risk tenders for this vendor.</p>
              ) : (
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Tender</th>
                      <th>Risk</th>
                      <th>Score</th>
                    </tr>
                  </thead>
                  <tbody>
                    {selectedVendor.flagged_tenders.slice(0, 15).map((t) => (
                      <tr key={t.tender_id} onClick={() => onJumpToTender(t.tender_id)}>
                        <td>
                          <button type="button" className="link-btn">
                            {t.tender_id}
                          </button>
                        </td>
                        <td>
                          <span className={`badge badge-${t.risk_level.toLowerCase()}`}>
                            {t.risk_level}
                          </span>
                        </td>
                        <td>{t.risk_score.toFixed(1)}</td>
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
