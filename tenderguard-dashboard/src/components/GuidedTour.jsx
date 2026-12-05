import React from "react";

export const TOUR_STEPS = [
  {
    title: "Overview & Key Audit KPIs",
    tab: "tenders",
    selectTopTender: false,
    body: "TenderGuard screens public procurement tenders using three independent, label-free layers: Domain Rule Screens, Unsupervised Isolation Forest, and Co-Bidding Network Graphs. The top KPI strip summarizes total volume, High/Medium risk alerts, estimated flagged overcharge, and suspicious vendor rings.",
    tip: "Scope reminder: High risk scores prioritize human audit review — they are statistical triage signals, not legal proof of collusion. Try the 'Red-Team Sandbox' button in the top bar anytime to test synthetic collusion scenarios live.",
  },
  {
    title: "Tenders Queue & Plain-English Story",
    tab: "tenders",
    selectTopTender: true,
    body: "Click any tender in the queue to open its Evidence Panel on the right. Start with the blue 'In Plain English' card at the top — it translates technical rules, cluster membership, and Estimated Public Overcharge into 2–3 jargon-free sentences with a concrete next step.",
    tip: "Use the Risk Level, Department, or Sort By (Est. Overcharge) controls to focus on the highest-impact contracts first.",
  },
  {
    title: "Human-in-the-Loop AI Re-Rank",
    tab: "tenders",
    selectTopTender: false,
    body: "When you mark a tender as Escalated or Cleared in the Auditor Review box, TenderGuard saves your decision to SQLite. Toggle 'AI Re-Rank (Auditor Feedback)' ON in the table toolbar to automatically boost unreviewed tenders that look most similar to your Escalated cases (and suppress ones matching Cleared cases).",
    tip: "Re-ranking uses cosine similarity over 13 observable bidding features — never ground-truth labels.",
  },
  {
    title: "Counterfactual What-If Bid Simulator",
    tab: "tenders",
    selectTopTender: true,
    body: "Open the collapsible 'What-If Bid Simulator' inside the Evidence Panel to drop a suspected cover bidder or adjust any quoted price, then click Run Simulation. You immediately see the Before → After Risk Score, Risk Level, and which red flags clear or trigger.",
    tip: "Simulations run on a cloned dataset in memory — the live audit store is never modified.",
  },
  {
    title: "Vendors Directory & Repeat Exposure",
    tab: "vendors",
    selectTopTender: false,
    body: "Switch to the Vendors tab to investigate who is repeatedly involved across contracts. Toggle 'Suspicious Only' to isolate members of detected co-bidding rings, inspect win shares and bid gaps, and click any Linked Tender to jump straight back to its Evidence Panel.",
    tip: "Helpful when an auditor suspects a shell network operating across multiple departments.",
  },
  {
    title: "Vendor Network & Temporal Ring Replay",
    tab: "network",
    selectTopTender: false,
    body: "The Vendor Network maps co-bidding relationships in Cytoscape.js, highlighting suspicious cliques in red. Use the Temporal Ring Replay slider or click Play to watch rings form quarter by quarter, then scroll down to the Win-Rotation Timeline to spot alternating color-coded winners.",
    tip: "Click any Tender ID in the Win-Rotation Timeline to open its full evidence record immediately.",
  },
  {
    title: "Executive Analytics & Case Exports",
    tab: "analytics",
    selectTopTender: false,
    body: "The Analytics tab gives audit leadership a macro view: 10-bin Risk Score distribution, Module 2 rule trigger counts, and Department / Category / District tables showing Flagged Spend and Estimated Overcharge hotspots.",
    tip: "Use 'Export Case Dossier' (printable HTML brief) or 'Export Audit CSV' anytime to share findings, or 'Upload Dataset' to audit your own CSVs.",
  },
];

export default function GuidedTour({
  open,
  stepIndex,
  onPrev,
  onNext,
  onClose,
}) {
  if (!open) return null;

  const total = TOUR_STEPS.length;
  const idx = Math.max(0, Math.min(stepIndex, total - 1));
  const step = TOUR_STEPS[idx];
  const isFirst = idx === 0;
  const isLast = idx === total - 1;
  const progressPct = ((idx + 1) / total) * 100;

  return (
    <aside
      className="tour-card"
      role="dialog"
      aria-label="Guided Walkthrough"
      aria-live="polite"
    >
      <div className="tour-header">
        <span className="tour-step-pill">
          Step {idx + 1} of {total}
        </span>
        <button
          type="button"
          className="tour-skip-btn"
          onClick={onClose}
        >
          Skip
        </button>
      </div>

      <div className="tour-progress-track">
        <div
          className="tour-progress-fill"
          style={{ width: `${progressPct}%` }}
        />
      </div>

      <h3 className="tour-title">{step.title}</h3>
      <p className="tour-body">{step.body}</p>
      <div className="tour-tip">{step.tip}</div>

      <div className="tour-actions">
        <button
          type="button"
          className="btn"
          disabled={isFirst}
          onClick={onPrev}
        >
          Back
        </button>
        {isLast ? (
          <button
            type="button"
            className="btn btn-primary"
            onClick={onClose}
          >
            Finish
          </button>
        ) : (
          <button
            type="button"
            className="btn btn-primary"
            onClick={onNext}
          >
            Next
          </button>
        )}
      </div>
    </aside>
  );
}
