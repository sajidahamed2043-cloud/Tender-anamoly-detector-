import React from "react";

function formatCompact(val) {
  const num = Number(val || 0);
  if (num >= 1_000_000) return `${(num / 1_000_000).toFixed(2)}M`;
  if (num >= 1_000) return `${(num / 1_000).toFixed(0)}k`;
  return num.toFixed(0);
}

export default function AuctionXRay({ bids, estimatedCost, fiscalImpact }) {
  if (!bids || bids.length === 0) return null;

  const sortedBids = [...bids].sort(
    (a, b) => Number(a.quoted_price) - Number(b.quoted_price)
  );
  const prices = sortedBids.map((b) => Number(b.quoted_price));
  const minBid = prices[0];
  const maxBid = prices[prices.length - 1];
  const est = Number(estimatedCost || 0);
  const baseline = Number(fiscalImpact?.expected_win_price || 0);
  const winPrice = Number(fiscalImpact?.win_price || minBid);
  const overcharge = Number(fiscalImpact?.estimated_overcharge || 0);
  const overchargePct = Number(fiscalImpact?.overcharge_pct || 0);

  const anchorValues = [...prices];
  if (est > 0) anchorValues.push(est);
  if (baseline > 0) anchorValues.push(baseline);

  const rawMin = Math.min(...anchorValues);
  const rawMax = Math.max(...anchorValues);
  const rawSpan = Math.max(rawMax - rawMin, rawMax * 0.05, 1);
  const pad = rawSpan * 0.1;
  const domainMin = rawMin - pad;
  const domainMax = rawMax + pad;
  const domainSpan = domainMax - domainMin;

  const W = 520;
  const H = 104;
  const padL = 22;
  const padR = 22;
  const plotW = W - padL - padR;
  const axisY = 58;

  const toX = (val) => padL + ((val - domainMin) / domainSpan) * plotW;

  // Compute slightly staggered y-offsets when bids are tightly clustered
  const plottedBids = [];
  let prevX = -Infinity;
  let staggerIdx = 0;
  const offsets = [0, -14, 14, -24, 24];
  for (const b of sortedBids) {
    const x = toX(Number(b.quoted_price));
    if (x - prevX < 14) {
      staggerIdx = (staggerIdx + 1) % offsets.length;
    } else {
      staggerIdx = 0;
    }
    prevX = x;
    const vsEstPct =
      est > 0 ? (((Number(b.quoted_price) - est) / est) * 100).toFixed(1) : "0.0";
    plottedBids.push({
      ...b,
      cx: x,
      cy: axisY + offsets[staggerIdx],
      vsEstPct,
    });
  }

  const spreadPct = minBid > 0 ? (((maxBid - minBid) / minBid) * 100).toFixed(1) : "0.0";
  const baselineX = baseline > 0 ? toX(baseline) : null;
  const estX = est > 0 ? toX(est) : null;
  const winX = toX(winPrice);

  return (
    <div className="xray-card" aria-label="Auction X-Ray Bid Spread">
      <div className="xray-header">
        <span className="xray-title">
          Auction X-Ray (Bid-Spread Strip){" "}
          <span
            className="info-dot"
            title="Plots every submitted bid to scale alongside the Engineer Estimate and Competitive Baseline so tight cover-bid clusters and overcharge gaps stand out visually."
          >
            ?
          </span>
        </span>
        <span className="muted" style={{ fontSize: "11px" }}>
          {formatCompact(rawMin)} – {formatCompact(rawMax)}
        </span>
      </div>

      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="xray-svg"
        role="img"
        aria-label="Horizontal bid spread chart"
      >
        {/* Horizontal axis track */}
        <line
          x1={padL}
          y1={axisY}
          x2={W - padR}
          y2={axisY}
          stroke="#cbd5e1"
          strokeWidth="2"
        />

        {/* Overcharge span highlight between Competitive Baseline and Winning Bid */}
        {overcharge > 0 && baselineX !== null && winX > baselineX && (
          <g>
            <rect
              x={baselineX}
              y={axisY - 7}
              width={Math.max(2, winX - baselineX)}
              height={14}
              fill="#fecaca"
              opacity="0.7"
              rx="2"
            >
              <title>
                Estimated Overcharge Span: +{overchargePct.toFixed(1)}% ({overcharge.toLocaleString()})
              </title>
            </rect>
          </g>
        )}

        {/* Competitive Baseline vertical dashed marker */}
        {baselineX !== null && (
          <g>
            <line
              x1={baselineX}
              y1={18}
              x2={baselineX}
              y2={H - 18}
              stroke="#0078d4"
              strokeWidth="1.8"
              strokeDasharray="4 3"
            />
            <text
              x={baselineX}
              y={13}
              textAnchor="middle"
              fontSize="9.5"
              fontWeight="700"
              fill="#005a9e"
            >
              Baseline
            </text>
          </g>
        )}

        {/* Engineer Estimate vertical marker */}
        {estX !== null && (
          <g>
            <line
              x1={estX}
              y1={24}
              x2={estX}
              y2={H - 16}
              stroke="#64748b"
              strokeWidth="1.6"
            />
            <text
              x={estX}
              y={H - 4}
              textAnchor="middle"
              fontSize="9.5"
              fontWeight="600"
              fill="#475569"
            >
              Est. Cost
            </text>
          </g>
        )}

        {/* Submitted Bid circle markers */}
        {plottedBids.map((b) => {
          const isWinner = Boolean(b.is_winner);
          const isSusp = Boolean(b.in_suspicious_cluster);
          const fill = isWinner ? "#15803d" : "#475569";
          return (
            <g key={b.bidder_id}>
              {isSusp && (
                <circle
                  cx={b.cx}
                  cy={b.cy}
                  r={9.5}
                  fill="none"
                  stroke="#dc2626"
                  strokeWidth="2"
                  opacity="0.85"
                />
              )}
              <circle
                cx={b.cx}
                cy={b.cy}
                r={isWinner ? 6 : 5}
                fill={fill}
                stroke="#ffffff"
                strokeWidth="1.5"
              >
                <title>
                  {`${b.bidder_id} (${b.vendor_name || ""})${isWinner ? " [Winner]" : ""}${
                    isSusp ? " [Suspicious Ring]" : ""
                  }: ${Number(b.quoted_price).toLocaleString(undefined, {
                    maximumFractionDigits: 2,
                  })} (${Number(b.vsEstPct) >= 0 ? "+" : ""}${b.vsEstPct}% vs Estimate)`}
                </title>
              </circle>
            </g>
          );
        })}
      </svg>

      <div className="xray-legend">
        <span>
          <i className="xray-dot" style={{ background: "#15803d" }} /> Winner
        </span>
        <span>
          <i className="xray-dot" style={{ background: "#475569" }} /> Other Bid
        </span>
        <span>
          <i
            className="xray-dot"
            style={{ background: "#ffffff", border: "2px solid #dc2626" }}
          />{" "}
          Suspicious Ring
        </span>
        <span>
          <i
            className="xray-line"
            style={{ borderTop: "2px dashed #0078d4" }}
          />{" "}
          Competitive Baseline
        </span>
        <span>
          <i
            className="xray-line"
            style={{ borderTop: "2px solid #64748b" }}
          />{" "}
          Engineer Estimate
        </span>
      </div>

      <div className="xray-takeaway">
        Spread between lowest and highest bid is <strong>{spreadPct}%</strong>
        {baseline > 0 && (
          <>
            ; winner sits{" "}
            <strong style={{ color: overcharge > 0 ? "#b91c1c" : "#15803d" }}>
              {overcharge > 0 ? `+${overchargePct.toFixed(1)}%` : "at/below"}
            </strong>{" "}
            local competitive baseline.
          </>
        )}
      </div>
    </div>
  );
}
