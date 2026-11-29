import React, { useEffect, useRef } from "react";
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

function colorForCluster(clusterId) {
  return CLUSTER_COLORS[Math.abs(Number(clusterId || 0)) % CLUSTER_COLORS.length];
}

export default function NetworkGraphView({
  graphData,
  loading,
  suspiciousOnly,
  onToggleSuspiciousOnly,
  minWeight,
  onChangeMinWeight,
  selectedVendor,
  vendorLoading,
  onSelectVendor,
  onClearVendor,
  onJumpToTender,
}) {
  const containerRef = useRef(null);
  const cyRef = useRef(null);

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

  return (
    <div className="main-split">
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
