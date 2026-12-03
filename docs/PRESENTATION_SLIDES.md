# TenderGuard — Final Project Review & Viva Presentation Deck (10 Slides)

> **Usage:** Ready-to-transfer 10-slide outline for PowerPoint / Google Slides. Every quantitative metric matches `docs/EVALUATION_CHAPTER.md` and `reports/evaluation/evaluation_report.md` verbatim.

---

## Slide 1: TenderGuard — Collusive Bidding Detection for Public Procurement

**Key Bullets:**
- **Problem:** Public procurement cartels (bid rotation, cover bidding, identical pricing, vendor rings) drain public budgets yet remain covert and unlabeled.
- **Core Challenge:** Supervised ML fails without ground-truth cartel labels, while single-rule heuristics trigger high false positives or miss uncodified schemes.
- **Solution:** **TenderGuard** — a 6-module, zero-label-leakage audit-triage system fusing **Domain Rule Screens**, **Unsupervised Isolation Forest**, and **Louvain Co-Bidding Network Analysis** inside a 4-tab React audit dashboard.
- **Scope:** Statistical audit-triage & prioritization tool supporting human investigators — **not** legal proof of collusion.

**Visual Cue:** Clean title layout with TenderGuard logo/badge + 3-pillar icon strip (`Rules` + `Isolation Forest` + `Co-Bidding Graph` → `Human Audit Triage`).

**Speaker Notes:**
"Good morning. Public procurement accounts for a massive share of government expenditure, and collusive bidding is notoriously hard to detect because confirmed cartel labels rarely exist. TenderGuard solves this with an explainable, strictly unsupervised 3-layer audit-triage platform built across six modular Python packages and an interactive React dashboard."

---

## Slide 2: System Architecture & Zero-Label-Leakage Boundary

**Key Bullets:**
- **Module 1 (`data_generator`):** Synthesizes visible procurement tables (`tenders.csv`, `bids.csv`, `vendors.csv`) and isolates hidden `labels.csv`.
- **Module 2 (`rule_screens`):** 4 data-driven screens (`repeated_bidder_pairs`, `rotating_winners`, `cover_bid_clustering`, `price_close_to_estimate`).
- **Module 3 (`anomaly_detection`):** 13 label-free bidding features → Unsupervised Isolation Forest (`sklearn` + pure-NumPy Liu et al. 2008 fallback) → `weighted` (`0.55` / `0.45`) fusion.
- **Module 4 (`network_graph`):** Weighted co-bidding NetworkX graph → Louvain community detection → suspicious vendor rings.
- **Module 5 (`api` + `tenderguard-dashboard`):** FastAPI + SQLite auditor triage + 4-tab React/Cytoscape.js dashboard + 4 forensic novelties.
- **Module 6 (`evaluation`):** Post-hoc 20-run multi-seed benchmark (**only** module that reads `labels.csv`).

**Visual Cue:** Left-to-right architecture block diagram with a bold red dashed firewall separating `labels.csv` (Module 6 only) from Modules 2–5.

**Speaker Notes:**
"Our architecture enforces strict separation of concerns. Notice the red firewall: `labels.csv` is physically isolated and never touched by Modules 2 through 5. Even our live CSV upload endpoint (`POST /upload`) actively rejects any file containing `is_collusive` or `pattern_type` with HTTP 400."

---

## Slide 3: Synthetic Benchmark & Anti-Leakage Protocol

**Key Bullets:**
- **Why Synthetic Benchmarking:** Real procurement portals lack unbiased ground-truth labels; controlled injection enables rigorous precision, recall, F1, and clean FPR measurement.
- **4 Canonical Collusion Patterns (Equal 25% Mix):**
  1. `bid_rotation` — recurring ring takes turns winning.
  2. `cover_bidding` — inflated/clustered losing bids mask a chosen winner.
  3. `identical_pricing` — near-identical bid pair inside a tender.
  4. `fixed_ring` — persistent vendor clique repeatedly co-bidding.
- **20-Run Multi-Seed Protocol:** `500` clean tenders + `120` vendors per run × **4 injection rates** (`5%`, `10%`, `20%`, `30%`) × **5 independent seeds** (`42, 101, 202, 303, 404`), reporting Mean ± 1 Std.
- **Anti-Leakage Controls:** Identical metadata distributions across clean/collusive tenders, randomized pre-ID shuffling, 13 observable features, and automated API leakage tests.

**Visual Cue:** 2×2 matrix iconizing the 4 collusion patterns alongside a `4 Rates × 5 Seeds = 20 Full Pipeline Runs` badge.

**Speaker Notes:**
"To avoid the classic synthetic-data trap of accidental metadata leakage, clean and collusive tenders share identical department, category, district, and cost distributions and are shuffled before assigning sequential tender IDs. Every metric we present today is averaged across five independent random seeds."

---

## Slide 4: Layer 1 & Layer 2 — Auditable Rules + Unsupervised Isolation Forest

**Key Bullets:**
- **Layer 1 — Domain Rule Screens (Module 2):**
  - Achieves **100.0% ± 0.0%** recall on `bid_rotation`, `cover_bidding`, and `fixed_ring` at 20% injection.
  - Strongest standalone F1 at moderate-to-high prevalence (**74.7% ± 3.7%** at 20%, **79.9% ± 1.6%** at 30%) with court-/audit-defensible explanations.
- **Layer 2 — Unsupervised Isolation Forest (Module 3):**
  - 13 label-free features (spread, CV, `log_min_pairwise_price_diff`, consecutive gap ratios, win-to-estimate ratio, historical co-occurrence).
  - Outperforms rules-only at realistic low prevalence: **50.2% ± 2.9%** vs. **30.2% ± 6.7%** F1 at 5%; **61.8% ± 4.6%** vs. **54.4% ± 4.4%** F1 at 10%.
  - Safety net for uncodified `identical_pricing`: lifts combined Medium+ recall from **7.1% ± 4.2%** (rules-only) to **40.6% ± 8.7%** (+33.5 pp) at 20% injection.
- **Weighted Fusion (`0.55` rule + `0.45` anomaly) + `p99.5` unflagged cutoff:** Rewards cross-layer corroboration and prevents single-outlier cutoff inflation.

**Visual Cue:** Embed `reports/evaluation/pattern_recall_comparison.png` showing per-pattern recall complementarity across Rules, Isolation Forest, Combined, and Network Graph.

**Speaker Notes:**
"Rules and Isolation Forest solve each other's blind spots. Rules give 100% recall and crystal-clear explanations on codified schemes, while Isolation Forest rescues low-prevalence F1 and catches uncodified identical-pricing anomalies."

---

## Slide 5: Layer 3 — Louvain Co-Bidding Network & Community Detection

**Key Bullets:**
- **Graph Construction:** Vendors are nodes; edges represent shared tender participation weighted by co-bidding frequency (`NetworkX`).
- **Louvain Community Detection:** Isolates dense, high-weight vendor cliques as suspicious clusters without labels.
- **Vendor-Level vs. Tender-Level Distinction:**
  - Delivers **100.0% ± 0.0%** recall on `fixed_ring` and **73.1% ± 24.8%** on `bid_rotation` (persistent coalitions).
  - Intentionally ignores tender-local pricing schemes (`cover_bidding`: **4.5% ± 4.9%**, `identical_pricing`: **2.6% ± 2.7%**), yielding **45.3% ± 5.2%** overall tender recall at 20%.
- **Low-Prevalence Precision Leader:** Highest precision and lowest clean FPR at realistic prevalence — **77.6% ± 10.8%** precision at **1.8% ± 1.0%** FPR (10% injection) and **66.6% ± 30.6%** precision at **2.1% ± 1.9%** FPR (5% injection).

**Visual Cue:** Screenshot of the **Vendor Network** Cytoscape.js graph showing the 4 red suspicious clusters (`suspicious_only=true`, 16 vendors, 26 edges).

**Speaker Notes:**
"Module 4 operates at the vendor level rather than the single-tender level. While its overall tender recall is 45.3% at 20% injection, it achieves 100% recall on fixed rings and 77.6% precision at 1.8% clean FPR at 10% prevalence—giving investigators a clean visual map of organized rings."

---

## Slide 6: Quantitative Evaluation Results (10% Benchmark & PR-AUC)

**Key Bullets:**
- **Primary Realistic Benchmark (10% Injection Rate, 5-Seed Mean ± 1 Std):**
  - **Combined (High only):** **71.4% ± 3.8% F1** | **64.5% ± 5.8%** Precision | **80.4% ± 3.3%** Recall | **5.0% ± 1.2%** Clean FPR *(beats Rules-only 54.4% F1 by +17.0 pp)*.
  - **Combined (Medium+):** **87.9% ± 3.4%** Recall (broad screening tier) | **19.5% ± 2.7%** Clean FPR.
  - **Network Graph clusters:** **77.6% ± 10.8%** Precision | **1.8% ± 1.0%** Clean FPR.
- **Continuous Ranking (PR-AUC / Average Precision) — `combined_risk_score` beats `rules_score` at 4/4 rates:**
  - **5%:** **0.794 ± 0.036** vs. 0.709 ± 0.082 (+0.085 AP)
  - **10%:** **0.826 ± 0.021** vs. 0.814 ± 0.025
  - **20%:** **0.845 ± 0.018** vs. 0.831 ± 0.009
  - **30%:** **0.868 ± 0.017** vs. 0.860 ± 0.016

**Visual Cue:** Side-by-side placement of `reports/evaluation/f1_and_fpr_by_rate.png` and `reports/evaluation/precision_recall_curves.png`.

**Speaker Notes:**
"At our primary realistic 10% collusion benchmark, the Combined High-risk tier reaches 71.4% F1 with just 5.0% clean FPR—17 percentage points above rules alone. Even more importantly for audit queues, our continuous `risk_score` beats rules-only Average Precision at every single injection rate from 5% to 30%."

---

## Slide 7: Forensic Novelties 1 & 2 — Active Learning & What-If Simulator

**Key Bullets:**
- **Novelty 1 — Human-in-the-Loop Active Learning Re-Ranking (`feedback_ranker.py`):**
  - Learns in real time from SQLite auditor decisions (`Escalated` = positive, `Cleared` = negative) via leave-one-out cosine similarity in standardized 13-feature Module 3 space.
  - Bounded `feedback_delta` in `[-15.0, +15.0]` refines priority without overriding extreme base scores, with plain-English explanations (`"Similar to 2 Escalated tender(s) (cosine=0.84)"`).
  - Strictly label-free (`GET /tenders?use_feedback=true`).
- **Novelty 2 — Counterfactual "What-If" Bid Simulator (`simulator.py`):**
  - Auditors drop suspected cover bidders or edit bid prices on any tender (`POST /tenders/{id}/simulate`).
  - Clones DataFrames (100% immutable live store), re-runs Modules 2 & 3, and displays a Before → After banner (`Original → Simulated` score/level, delta badge, cleared/added flags, and plain-English summary).

**Visual Cue:** Two-column UI callout: left showing `AI Re-Rank (Auditor Feedback)` toggle + `+6.4` delta pill; right showing the `What-If Bid Simulator` Before → After comparison banner.

**Speaker Notes:**
"Beyond static scoring, we built four forensic novelties. First, Active Learning Re-Ranking lets auditors steer the priority queue simply by marking tenders Escalated or Cleared. Second, the What-If Bid Simulator answers counterfactual audit questions—like 'would this red flag disappear if we drop this suspected cover bidder?'—without touching the live dataset."

---

## Slide 8: Forensic Novelties 3 & 4 — Fiscal Impact & Temporal Ring Replay

**Key Bullets:**
- **Novelty 3 — Estimated Public Overcharge / Fiscal Impact Estimator (`fiscal_impact.py`):**
  - Builds a strictly unsupervised competitive baseline using **only** predicted `Low`-risk tenders: median `win_price / estimated_cost` by `(category, district)` (≥5) → `category` (≥5) → `global`.
  - Surfaces `Est. Flagged Overcharge` in the KPI bar (`/stats`), per-tender `Fiscal Impact` callout (`/tenders/{id}`), `sort_by=estimated_overcharge`, department/category/district breakdowns (`/analytics`), CSV exports, and HTML Case Dossiers.
- **Novelty 4 — Temporal Ring Replay & Win-Rotation Timeline (`temporal_rings.py`):**
  - Quarter-by-quarter cumulative graph replay (`GET /graph?up_to_period=YYYY-Q#`) with range slider and **Play / Pause** auto-advance.
  - **Suspicious Ring Win-Rotation Timeline** (`GET /rings/timeline`): chronological sequence of co-bid tenders per cluster with consistent color-coded winner pills that make turn-taking immediately visible.

**Visual Cue:** Top-to-bottom split: **Est. Flagged Overcharge** KPI + **Fiscal Impact** callout on the left; **Temporal Ring Replay** slider + color-coded **Win-Rotation Timeline** table on the right.

**Speaker Notes:**
"Third, the Fiscal Impact Estimator translates statistical risk into public money at stake using only predicted Low-risk tenders as the competitive baseline. Fourth, Temporal Ring Replay lets investigators hit Play to watch vendor rings form quarter by quarter and inspect exact chronological win-rotation sequences."

---

## Slide 9: 4-Tab Audit Dashboard, Case Dossiers & Engineering Rigor

**Key Bullets:**
- **4-Tab High-Density Enterprise UI (`tenderguard-dashboard/`):**
  1. **Tenders & Evidence:** Filterable table, AI Re-Rank toggle, Fiscal Impact callout, What-If Simulator, SQLite Auditor Review, **Export Case Dossier** (XSS-escaped, `@media print`-ready HTML), and **Export Audit CSV**.
  2. **Vendors:** Searchable directory with `Suspicious Only` filter and cross-tender drill-down.
  3. **Vendor Network:** Cytoscape.js graph + Temporal Replay + Win-Rotation Timeline.
  4. **Analytics:** 10-bin score histogram, rule triggers, and Department / Category / District risk & overcharge tables.
- **Live Upload (`POST /upload`) & One-Click Demo (`.\start_tenderguard.ps1`):** Recomputes Modules 2–4 live on new CSVs while rejecting label columns.
- **Automated Verification & CI:** **46/46 `pytest`** tests, `verify_evidence_panel.py`, `verify_novelties.py`, Vitest + Vite build, and parallel GitHub Actions CI (`.github/workflows/ci.yml`).

**Visual Cue:** 2×2 screenshot collage of the 4 dashboard tabs + green `46/46 pytest · CI Passing` status badge.

**Speaker Notes:**
"Everything comes together in a single-command launch (`.\start_tenderguard.ps1`) backed by 46 automated Python tests, two standalone end-to-end verification scripts, Vitest UI tests, and GitHub Actions CI running on every push."

---

## Slide 10: Honest Limitations, Scope Boundary & Future Work

**Key Bullets:**
- **Explicit Scope Boundary:** TenderGuard is an **audit-triage and screening tool**, never legal proof of bid rigging; human investigation and documentary due process remain mandatory.
- **Documented Failure Modes & Mitigations:**
  1. **Synthetic-to-Real Gap:** Real registries include consortium bids, framework contracts, and regional monopolies requiring agency-level calibration.
  2. **Small-Sample FPR Spike at 5% (`repeated_bidder_pairs`):** Rules-only clean FPR rises to **21.0% ± 7.2%** (mitigated by Combined High-only at **6.0% ± 0.5%** FPR; future: minimum co-occurrence floor / Poisson null model).
  3. **Isolation Forest Masking at 30%:** Standalone recall drops from **88.5% ± 3.8%** (5%) to **45.6% ± 1.8%** (30%) when anomalies cease to be rare (mitigated by Module 2 rules at **79.9% ± 1.6%** F1).
  4. **`identical_pricing` Recall Ceiling:** Reaches **40.6% ± 8.7%** (Combined Medium+ at 20%) because a single tight pair perturbs only 2 of 13 features; future: dedicated pairwise-gap rule screen in Module 2.

**Visual Cue:** Clean two-column layout: **Known Limitations (Measured)** on the left, **Targeted Next Steps** on the right, with a footer callout stating *"Audit Triage ≠ Legal Proof"*.

**Speaker Notes:**
"Finally, we are transparent about where the system struggles—small-sample rule FPR at 5%, unsupervised masking at 30%, and the identical-pricing recall ceiling—each directly measured by Module 6 and paired with a concrete engineering roadmap. Thank you, and I'm happy to run a live demo or take questions."
