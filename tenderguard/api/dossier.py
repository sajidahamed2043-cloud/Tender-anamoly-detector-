"""Self-contained, print-ready HTML Case Dossier generator for TenderGuard."""

from __future__ import annotations

from datetime import datetime, timezone
import html
from typing import Any


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def render_tender_dossier_html(detail: dict[str, Any]) -> str:
    """Render a self-contained, XSS-safe, print-friendly HTML audit brief for a tender."""
    tender = detail["tender"]
    bids = detail.get("bids", [])
    rule_screens = detail.get("rule_screens", [])
    anomaly = detail.get("anomaly", {})
    fiscal = detail.get("fiscal_impact") or {}
    plain = detail.get("plain_english_summary") or {}
    review = detail.get("review") or {
        "review_status": tender.get("review_status", "Unreviewed"),
        "auditor_notes": tender.get("auditor_notes", ""),
        "updated_at": None,
    }

    tid = _esc(tender["tender_id"])
    risk_level = str(tender.get("risk_level", "Low"))
    risk_level_cls = risk_level.lower() if risk_level.lower() in ("high", "medium", "low") else "low"
    risk_score = float(tender.get("risk_score", 0.0))
    est_cost = float(tender.get("estimated_cost", 0.0))
    generated_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    review_status = _esc(review.get("review_status", "Unreviewed"))
    raw_notes = str(review.get("auditor_notes", "") or "").strip()
    notes_html = (
        _esc(raw_notes).replace("\n", "<br>")
        if raw_notes
        else '<span class="muted">No auditor notes recorded.</span>'
    )
    updated_at = _esc(review.get("updated_at") or "Not yet reviewed")

    rule_rows_html: list[str] = []
    for s in rule_screens:
        fired = bool(s.get("flagged", False))
        badge = (
            '<span class="badge badge-high">FLAGGED</span>'
            if fired
            else '<span class="badge badge-low">Clear</span>'
        )
        reason = _esc(s.get("reason") or "—")
        rule_rows_html.append(
            f"<tr>"
            f"<td><strong>{_esc(s.get('screen'))}</strong></td>"
            f"<td>{badge}</td>"
            f'<td class="num">{float(s.get("score", 0.0)):.2f}</td>'
            f"<td>{reason}</td>"
            f"</tr>"
        )

    bid_rows_html: list[str] = []
    for b in bids:
        winner_badge = ' <span class="badge badge-winner">Winner</span>' if b.get("is_winner") else ""
        susp_badge = (
            ' <span class="badge badge-high">Suspicious Ring</span>'
            if b.get("in_suspicious_cluster")
            else ""
        )
        bid_rows_html.append(
            f"<tr>"
            f'<td class="num">{int(b.get("rank", 0))}</td>'
            f"<td><strong>{_esc(b.get('bidder_id'))}</strong>{winner_badge}</td>"
            f"<td>{_esc(b.get('vendor_name'))}</td>"
            f'<td class="num">{float(b.get("quoted_price", 0.0)):,.2f}</td>'
            f"<td>Cluster {_esc(b.get('cluster_id'))}{susp_badge}</td>"
            f"</tr>"
        )

    anom_score = float(anomaly.get("anomaly_score", 0.0))
    anom_pct = float(anomaly.get("anomaly_percentile", 0.0))
    anom_flag = bool(anomaly.get("is_anomaly", False))
    anom_badge = (
        '<span class="badge badge-high">ANOMALY</span>'
        if anom_flag
        else '<span class="badge badge-low">Normal</span>'
    )
    anom_drivers = _esc(anomaly.get("top_anomaly_features") or "None")

    win_price = float(fiscal.get("win_price", 0.0))
    expected_win_price = float(fiscal.get("expected_win_price", 0.0))
    est_overcharge = float(fiscal.get("estimated_overcharge", 0.0))
    overcharge_pct = float(fiscal.get("overcharge_pct", 0.0))
    baseline_ratio = float(fiscal.get("baseline_ratio", 0.0))
    baseline_scope = _esc(fiscal.get("baseline_scope") or "global")

    plain_headline = _esc(plain.get("headline") or "")
    plain_bullets = "".join(
        f"<li>{_esc(b)}</li>" for b in (plain.get("why_flagged") or [])
    )
    plain_action = _esc(plain.get("recommended_action") or "")
    plain_section_html = (
        f"""
    <div class="review-box" style="margin-bottom:14px; border-left-color:#0078d4; background:#eff6ff;">
      <div class="meta-label" style="color:#005a9e;">In Plain English — Case Story</div>
      <div style="font-size:13.5px; font-weight:700; margin-top:4px;">{plain_headline}</div>
      <ul style="margin:6px 0 6px 18px; padding:0;">{plain_bullets}</ul>
      <div><strong>Recommended Next Step:</strong> {plain_action}</div>
    </div>
"""
        if plain_headline
        else ""
    )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>TenderGuard Case Dossier — {tid}</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 24px;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      font-size: 13px;
      color: #0f172a;
      background: #f8fafc;
    }}
    .sheet {{
      max-width: 920px;
      margin: 0 auto;
      background: #ffffff;
      border: 1px solid #cbd5e1;
      border-radius: 6px;
      padding: 24px 28px;
    }}
    .header {{
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      border-bottom: 2px solid #0f172a;
      padding-bottom: 12px;
      margin-bottom: 14px;
    }}
    .brand {{ font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em; color: #0078d4; }}
    h1 {{ margin: 4px 0 0; font-size: 22px; }}
    .disclaimer {{
      background: #fffbeb;
      border: 1px solid #fcd34d;
      color: #92400e;
      padding: 8px 12px;
      border-radius: 4px;
      font-size: 12px;
      margin-bottom: 16px;
    }}
    h2 {{
      font-size: 14px;
      text-transform: uppercase;
      letter-spacing: 0.03em;
      color: #334155;
      border-bottom: 1px solid #e2e8f0;
      padding-bottom: 4px;
      margin: 18px 0 10px;
    }}
    .meta-grid {{
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 10px;
    }}
    .meta-item {{
      background: #f8fafc;
      border: 1px solid #e2e8f0;
      border-radius: 4px;
      padding: 8px 10px;
    }}
    .meta-label {{ font-size: 11px; color: #64748b; text-transform: uppercase; font-weight: 600; }}
    .meta-val {{ font-size: 13.5px; font-weight: 600; margin-top: 2px; }}
    .review-box {{
      background: #f8fafc;
      border: 1px solid #e2e8f0;
      border-left: 4px solid #0078d4;
      border-radius: 4px;
      padding: 10px 12px;
    }}
    table {{ width: 100%; border-collapse: collapse; font-size: 12.5px; }}
    th, td {{ padding: 7px 8px; border-bottom: 1px solid #e2e8f0; text-align: left; vertical-align: top; }}
    th {{ background: #f8fafc; font-weight: 700; color: #475569; font-size: 11.5px; text-transform: uppercase; }}
    th.num, td.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
    .badge {{ display: inline-block; padding: 2px 7px; border-radius: 4px; font-size: 11px; font-weight: 700; }}
    .badge-high {{ background: #fef2f2; color: #b91c1c; border: 1px solid #fca5a5; }}
    .badge-medium {{ background: #fffbeb; color: #b45309; border: 1px solid #fcd34d; }}
    .badge-low {{ background: #f1f5f9; color: #475569; border: 1px solid #cbd5e1; }}
    .badge-winner {{ background: #ecfdf5; color: #047857; border: 1px solid #6ee7b7; }}
    .muted {{ color: #64748b; }}
    @media print {{
      body {{ background: #ffffff; padding: 0; }}
      .sheet {{ border: none; border-radius: 0; padding: 0; max-width: 100%; }}
    }}
  </style>
</head>
<body>
  <div class="sheet">
    <div class="header">
      <div>
        <div class="brand">TenderGuard — Procurement Audit Case Dossier</div>
        <h1>Tender {tid}</h1>
        <div class="muted" style="margin-top:4px;">Generated: {_esc(generated_utc)}</div>
      </div>
      <div style="text-align:right;">
        <span class="badge badge-{risk_level_cls}" style="font-size:13px;">{_esc(risk_level)} Risk ({risk_score:.1f}/100)</span>
      </div>
    </div>

    <div class="disclaimer">
      <strong>Scope Disclaimer:</strong> For human audit triage only — statistical red flags and network clusters do not constitute legal proof of collusion.
    </div>
{plain_section_html}
    <h2>1. Tender Metadata &amp; Risk Summary</h2>
    <div class="meta-grid">
      <div class="meta-item"><div class="meta-label">Department</div><div class="meta-val">{_esc(tender.get('department'))}</div></div>
      <div class="meta-item"><div class="meta-label">Category</div><div class="meta-val">{_esc(tender.get('category'))}</div></div>
      <div class="meta-item"><div class="meta-label">District</div><div class="meta-val">{_esc(tender.get('district'))}</div></div>
      <div class="meta-item"><div class="meta-label">Estimated Cost</div><div class="meta-val">{est_cost:,.2f}</div></div>
      <div class="meta-item"><div class="meta-label">Published Date</div><div class="meta-val">{_esc(tender.get('published_date'))}</div></div>
      <div class="meta-item"><div class="meta-label">Closing Date</div><div class="meta-val">{_esc(tender.get('closing_date'))}</div></div>
    </div>

    <h2>2. Estimated Public Overcharge (Fiscal Impact)</h2>
    <div class="meta-grid">
      <div class="meta-item"><div class="meta-label">Winning Bid</div><div class="meta-val">{win_price:,.2f}</div></div>
      <div class="meta-item"><div class="meta-label">Competitive Baseline ({baseline_scope}, {baseline_ratio:.4f}x)</div><div class="meta-val">{expected_win_price:,.2f}</div></div>
      <div class="meta-item"><div class="meta-label">Estimated Overcharge</div><div class="meta-val" style="color:#b91c1c;">{est_overcharge:,.2f} (+{overcharge_pct:.1f}%)</div></div>
    </div>

    <h2>3. Auditor Review</h2>
    <div class="review-box">
      <div><strong>Review Status:</strong> {review_status} &nbsp;|&nbsp; <span class="muted">Last Updated: {updated_at}</span></div>
      <div style="margin-top:6px;"><strong>Auditor Notes:</strong><br>{notes_html}</div>
    </div>

    <h2>4. Rule-Based Red Flags &amp; Isolation Forest Drivers</h2>
    <table>
      <thead>
        <tr>
          <th>Rule Screen</th>
          <th>Status</th>
          <th class="num">Score</th>
          <th>Plain-Language Reason</th>
        </tr>
      </thead>
      <tbody>
        {''.join(rule_rows_html)}
      </tbody>
    </table>
    <div style="margin-top:10px; padding:8px 10px; background:#f8fafc; border:1px solid #e2e8f0; border-radius:4px;">
      <strong>Isolation Forest Anomaly Score:</strong> {anom_score:.1f}/100 ({anom_pct:.0f}th percentile) {anom_badge}<br>
      <strong>Top Anomaly Drivers:</strong> <code>{anom_drivers}</code>
    </div>

    <h2>5. Bids &amp; Co-Bidding Cluster Membership ({len(bids)} Bids)</h2>
    <table>
      <thead>
        <tr>
          <th class="num">Rank</th>
          <th>Bidder ID</th>
          <th>Vendor Name</th>
          <th class="num">Quoted Price</th>
          <th>Co-Bidding Cluster</th>
        </tr>
      </thead>
      <tbody>
        {''.join(bid_rows_html)}
      </tbody>
    </table>
  </div>
</body>
</html>
"""
