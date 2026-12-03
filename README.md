# TenderGuard — Collusive Bidding Detection for Public Procurement

[![TenderGuard CI](https://github.com/sajidahamed2043-cloud/Tender-anamoly-detector-/actions/workflows/ci.yml/badge.svg)](https://github.com/sajidahamed2043-cloud/Tender-anamoly-detector-/actions/workflows/ci.yml)

**TenderGuard** is a modular procurement-audit system that combines domain rule screens, unsupervised Isolation Forest anomaly detection, and co-bidding network community detection to surface suspicious bidding patterns for human review.

> **Scope & Disclaimer:** TenderGuard is an **audit-triage and screening tool**. High risk scores, triggered red flags, and suspicious vendor clusters indicate statistical anomalies warranting human investigation — they do **not** constitute legal proof of bid rigging or collusion.

---

## Architecture (6 Modules)

```text
[Module 1: tenderguard.data_generator]
   tenders.csv, bids.csv, vendors.csv          (visible tables)
   labels.csv                                  (hidden ground truth — eval only)
          |
          +--> [Module 2: tenderguard.rule_screens]
          |      4 data-driven screens: repeated_bidder_pairs, rotating_winners,
          |      cover_bid_clustering, price_close_to_estimate + combine_screens()
          |
          +--> [Module 3: tenderguard.anomaly_detection]
          |      13 label-free features -> Unsupervised Isolation Forest (sklearn
          |      with pure-NumPy Liu et al. 2008 fallback) -> weighted combine_risk_score()
          |
          +--> [Module 4: tenderguard.network_graph]
                 Weighted co-bidding NetworkX graph -> Louvain community detection
                 -> suspicious vendor rings + vendor_risk_profile() + node-link JSON
                         |
                         +--> [Module 5: tenderguard.api + tenderguard-dashboard/]
                         |      FastAPI audit API + SQLite review triage + React/Cytoscape.js
                         |      4-tab dashboard (Tenders & Evidence, Vendors, Vendor Network, Analytics)
                         |
                         +--> [Module 6: tenderguard.evaluation]
                                Multi-rate (5%-30%), multi-seed (5 seeds) benchmark,
                                PR-AUC curves, and PNG charts (uses labels.csv only here)
```

### Zero-Label-Leakage Guarantee
- `labels.csv` is generated as a completely separate file and is **never** read by Modules 2–5.
- `tenderguard.api` explicitly rejects (`HTTP 400`) any uploaded CSV containing `is_collusive` or `pattern_type`, and all endpoints (`/tenders`, `/tenders/{id}/simulate`, `/tenders/{id}/dossier`, `/vendors`, `/graph`, `/rings/timeline`, `/stats`, `/analytics`, `/export`) omit all ground-truth fields.
- In Module 1, clean and collusive tenders share the exact same metadata distributions and are randomly shuffled before sequential `tender_id` assignment.

---

## Audit Dashboard & API Features (Module 5)

### Four Dashboard Tabs (`tenderguard-dashboard/`)
1. **Tenders & Evidence** — Filterable (`department`, `risk_level`, `review_status`, `vendor_id`, `min_score`), sortable (including `estimated_overcharge`), paginated tender table paired with a full Evidence Panel:
   - **AI Re-Rank (Auditor Feedback):** Human-in-the-Loop active learning toggle (`GET /tenders?use_feedback=true`, `feedback_ranker.py`) that learns in real time from `Escalated` and `Cleared` reviews via leave-one-out cosine similarity in standardized 13-feature Module 3 space (bounded `[-15, +15]` delta), displaying `Adj. Score`, `±delta` pills, and plain-English reasons.
   - **What-If Bid Simulator:** Collapsible counterfactual simulator (`POST /tenders/{tender_id}/simulate`, `simulator.py`) letting auditors drop suspected cover bidders or adjust bid prices on a cloned dataset and view Before → After Risk Score, Risk Level, and cleared/added red flags without mutating live store state.
   - **Fiscal Impact Callout:** Unsupervised public overcharge estimate (`fiscal_impact.py`) showing `Winning Bid`, `Competitive Baseline` (derived strictly from predicted `Low`-risk empirical medians), and `Est. Overcharge (+X.X%)`.
   - **Auditor Review (SQLite-persisted):** Set review status (`Unreviewed`, `Under Review`, `Escalated`, `Cleared`) and record notes via `PATCH /tenders/{tender_id}/review`.
   - **Export Case Dossier:** One-click download of a self-contained, XSS-escaped, `@media print`-ready HTML audit brief (`GET /tenders/{tender_id}/dossier`) including the Fiscal Impact summary block.
   - **Export Audit CSV:** Bulk CSV export (`GET /export`) honoring active `risk_level` and `review_status` filters, including `estimated_overcharge`.
2. **Vendors** — Searchable, sortable, paginated Vendor Directory (`GET /vendors`) with a `Suspicious Only` toggle and side panel showing vendor risk metrics plus **Linked Tenders** (click any tender to jump straight to its evidence panel).
3. **Vendor Network** — Interactive Cytoscape.js co-bidding ring graph (`GET /graph`, defaulting to `suspicious_only=true` for readability, with `Fit View`, `Reset Selection`, and full-graph `min_weight` controls), paired with:
   - **Temporal Ring Replay:** Quarter-by-quarter cumulative replay bar (`GET /graph?up_to_period=YYYY-Q#`, `temporal_rings.py`) with range slider, **Play / Pause** auto-advance, and live tender/edge counts.
   - **Suspicious Ring Win-Rotation Timeline:** Cluster selector (`GET /rings/timeline`) displaying color-coded chronological winning-vendor sequences and one-click drill-down to **Tenders & Evidence**.
4. **Analytics** — Macro-level executive view (`GET /analytics`) with 10-bin Risk Score Distribution histogram, Module 2 Rule Screen Triggers breakdown, and Department / Category / District Risk Breakdown tables (including flagged rate, total flagged estimated spend, and **Est. Overcharge**).
- **Live Dataset Upload:** Top-bar **Upload Dataset** modal submits replacement `tenders.csv`, `bids.csv`, and `vendors.csv` to `POST /upload`, validates schemas (rejecting label columns), recomputes Modules 2–4 and fiscal baselines, resets stale reviews, and refreshes all tabs.

### API Endpoints (`tenderguard.api`)

| Method & Path | Description |
| --- | --- |
| `GET /tenders` | Paginated, sortable tender list (`department`, `risk_level`, `review_status`, `vendor_id`, `min_score`, `max_score`, `sort_by=estimated_overcharge`, and `use_feedback=true` for Active Learning re-ranking) |
| `GET /tenders/{tender_id}` | Full evidence panel: enriched bids, 4 rule screen outputs, Isolation Forest anomaly score/drivers, `fiscal_impact` estimate, bidder cluster summary, and SQLite review state |
| `POST /tenders/{tender_id}/simulate` | Stateless counterfactual "What-If" bid simulator (drop bidders or edit prices without mutating live store; returns `original`, `simulated`, `delta`, and plain-English `summary`) |
| `PATCH /tenders/{tender_id}/review` | Persist auditor `review_status` (`Unreviewed` / `Under Review` / `Escalated` / `Cleared`) and `auditor_notes` to `data/audit_reviews.db` |
| `GET /tenders/{tender_id}/dossier` | Download self-contained, print-ready, XSS-safe HTML Case Dossier (`tenderguard_dossier_{tender_id}.html`) with Fiscal Impact summary |
| `GET /vendors` | Paginated, searchable, sortable Vendor Directory (`suspicious_only`, `search`, `sort_by`, `order`) |
| `GET /vendors/{vendor_id}` | Vendor network risk profile plus `recent_tenders` and `flagged_tenders` lists |
| `GET /graph` | NetworkX node-link JSON (`suspicious_only=true` default; optional `min_weight` and `up_to_period=YYYY-Q#` cumulative replay filter + `available_periods` / `period_summary`) |
| `GET /rings/timeline` | Chronological win-rotation timelines and member win counts for every detected suspicious cluster (`available_periods` + `clusters`) |
| `GET /stats` | Summary KPIs: total tenders/vendors, counts by `risk_level` and `review_status`, `total_flagged_overcharge`, `high_risk_overcharge`, suspicious clusters, and top departments |
| `GET /analytics` | Macro risk breakdowns by `department`, `category`, `district` (including `estimated_overcharge`), 10-bin `score_distribution`, and `rule_trigger_counts` |
| `GET /export` | Stream downloadable `tenderguard_audit_report.csv` (optional `risk_level` & `review_status` filters; includes `estimated_overcharge`; zero label columns) |
| `POST /upload` | Multipart upload of `tenders_file`, `bids_file`, `vendors_file` CSVs; validates schemas, rejects label leakage, recomputes Modules 2–4 and fiscal baselines |

---

## Quickstart

### One-Command Full-Stack Launch (Recommended)
```powershell
npm run dev
```
Starts both the **FastAPI backend** (`uvicorn --reload` on port `8000`) and the **React/Vite dashboard** (port `5173`) concurrently in one terminal with `[API]` / `[WEB]` log prefixes, auto-generating `data/` or installing frontend dependencies if missing, and stopping both cleanly on `Ctrl+C`:
- **Audit Dashboard:** `http://localhost:5173`
- **FastAPI Swagger Docs:** `http://127.0.0.1:8000/docs`

Alternatively, on Windows PowerShell you can launch with `.\start_tenderguard.ps1`.

### Manual Setup & CLI Commands
```powershell
# 1. Install Python dependencies
pip install -r requirements.txt

# 2. Generate synthetic procurement dataset (Module 1)
python -m tenderguard.data_generator --n-clean 500 --n-collusive 150 --seed 42 --out-dir data/

# 3. Run individual module sanity reports (Modules 2-4)
python -m tenderguard.rule_screens --data-dir data/
python -m tenderguard.anomaly_detection --data-dir data/
python -m tenderguard.network_graph --data-dir data/

# 4. Run full 20-run formal evaluation sweep (Module 6: 4 rates x 5 seeds)
python -m tenderguard.evaluation --rates 0.05 0.10 0.20 0.30 --seeds 42 101 202 303 404 --out-dir reports/evaluation/

# 5. Launch backend & React dashboard manually (Module 5)
python -m tenderguard.api
cd tenderguard-dashboard; npm install; npm run dev

# 6. Run full verification suites
python -m pytest -v
python scripts/verify_evidence_panel.py
cd tenderguard-dashboard; npm test; npm run build
```

---

## Headline Evaluation Results (Module 6)

Evaluated across **5 independent seeds** (`42, 101, 202, 303, 404`) x **4 collusion injection rates** (`5%, 10%, 20%, 30%`, `n_clean=500`, equal 25% pattern mix across `bid_rotation`, `cover_bidding`, `identical_pricing`, `fixed_ring`; active Isolation Forest backend: `sklearn`). Full tables are in [reports/evaluation/evaluation_report.md](reports/evaluation/evaluation_report.md), a full academic write-up covering methodology, anti-leakage protocol, layer-by-layer justification, and limitations is available in [docs/EVALUATION_CHAPTER.md](docs/EVALUATION_CHAPTER.md), and a 5-minute live walkthrough plus 12 examiner Q&As are in [docs/VIVA_AND_DEMO_GUIDE.md](docs/VIVA_AND_DEMO_GUIDE.md).

### 10% Injection Rate Headline Comparison (Mean ± 1 Std)

| Detector | Precision | Recall | F1 | Clean FPR |
| --- | ---: | ---: | ---: | ---: |
| Rules-only (Module 2) | 41.5% ± 4.7% | 79.6% ± 2.4% | 54.4% ± 4.4% | 12.8% ± 2.5% |
| Isolation Forest alone | 50.9% ± 3.8% | 78.6% ± 6.1% | 61.8% ± 4.6% | 8.5% ± 0.8% |
| Combined (Medium+) | 33.8% ± 3.5% | **87.9% ± 3.4%** | 48.8% ± 4.0% | 19.5% ± 2.7% |
| **Combined (High only)** | 64.5% ± 5.8% | 80.4% ± 3.3% | **71.4% ± 3.8%** | 5.0% ± 1.2% |
| Network Graph clusters | **77.6% ± 10.8%** | 50.7% ± 1.0% | 61.1% ± 2.9% | **1.8% ± 1.0%** |

### Continuous Score Ranking (Average Precision / PR-AUC)

| Injection Rate | **Combined `risk_score` AP** | Rules-only Score AP | Isolation Forest `anomaly_score` AP |
| ---: | ---: | ---: | ---: |
| **5%** | **0.794 ± 0.036** | 0.709 ± 0.082 | 0.527 ± 0.059 |
| **10%** | **0.826 ± 0.021** | 0.814 ± 0.025 | 0.599 ± 0.045 |
| **20%** | **0.845 ± 0.018** | 0.831 ± 0.009 | 0.623 ± 0.035 |
| **30%** | **0.868 ± 0.017** | 0.860 ± 0.016 | 0.613 ± 0.027 |

### Evaluation Charts
- ![F1 and Clean FPR vs Injection Rate](reports/evaluation/f1_and_fpr_by_rate.png)
- ![Per-Pattern Recall Comparison](reports/evaluation/pattern_recall_comparison.png)
- ![Precision-Recall Curves](reports/evaluation/precision_recall_curves.png)

---

## Honest Limitations

1. **Small-sample FPR noise at 5% prevalence (`repeated_bidder_pairs`):** At 5% injection (~6–7 tenders per ring), the pair co-occurrence distribution's standard deviation shrinks, pulling the `mean + 3.5σ` cutoff down into random co-appearances and raising Rules-only clean FPR to **21.0% ± 7.2%** (F1 **30.2% ± 6.7%**). At low prevalence, Combined (`High` only: **57.0% ± 1.5%** F1, **6.0% ± 0.5%** FPR) and Isolation Forest (**50.2% ± 2.9%** F1) are substantially more reliable.
2. **Isolation Forest anomaly masking at high prevalence (30%):** Standalone Isolation Forest recall drops from **88.5% ± 3.8%** (at 5%) to **45.6% ± 1.8%** (at 30%) because collusive tenders cease to be rare in feature space — classic unsupervised masking.
3. **`identical_pricing` recall ceiling:** While Isolation Forest lifts `identical_pricing` recall from **7.1% ± 4.2%** (rules-only) to **40.6% ± 8.7%** (Combined Medium+) at 20% injection, a majority of `identical_pricing` cases still evade detection because a single near-identical pair in a 6–8 bidder tender perturbs only 2 of 13 features. Adding a dedicated pairwise-gap rule screen is the most direct next improvement.
4. **Synthetic benchmark scope:** All metrics are measured on synthetic procurement tenders from Module 1; real-world procurement data will require domain calibration for missing bids, consortium bidding, and legitimate framework contracts.
