# TenderGuard — Live Demo Script & Examiner Viva Q&A Guide

This guide equips the presenter to run a crisp **5-minute live demonstration** (plus a **90-second Forensic Novelties extension**) of TenderGuard and answer **14 tough technical and statistical viva questions** backed by exact codebase design choices and verified Module 6 evaluation metrics.

---

## Part 1: 5-Minute Live Demo Walkthrough

### Pre-Flight Checklist (30 Seconds Before Presenting)
- Ensure you are in the repository root (`C:\Users\DELL\Desktop\tender anamoly detector\`).
- Confirm no other process is using ports `8000` (FastAPI) or `5173` (Vite).
- Keep a browser window ready alongside PowerShell so the panel can see the single-command startup.

---

### Step 1 — One-Click Launch (~30 seconds)
**Action:** Run the Windows PowerShell launcher:
```powershell
.\start_tenderguard.ps1
```
Open `http://localhost:5173` in the browser (and optionally mention Swagger API docs at `http://127.0.0.1:8000/docs`).

**Talking Points:**
- `start_tenderguard.ps1` verifies Python and Node/npm, auto-generates the default synthetic dataset (`500` clean + `150` collusive tenders, `120` vendors, seed `42`) if `data/*.csv` is missing, installs frontend dependencies if needed, and starts both FastAPI (`:8000`) and the React/Vite dashboard (`:5173`) with clean `Ctrl+C` teardown.
- Point briefly to the top KPI strip (`GET /stats`): **650** tenders, **120** vendors, risk distribution (**High / Medium / Low**), and **4** suspicious vendor clusters detected completely unsupervised.

---

### Step 2 — Tenders & Evidence Tab (~60 seconds)
**Action:**
1. On the default **Tenders & Evidence** tab, set the **Risk Level** filter to `High`.
2. Click the top flagged tender (e.g., `TND-0329`, score `76.51`, High risk) to open its **Evidence Panel** on the right.

**Talking Points:**
- Walk down the Evidence Panel from top to bottom:
  - **Tender Metadata**: Department, category, district, estimated cost, and published/closing dates (`GET /tenders/{tender_id}`).
  - **Rule-Based Red Flags (Module 2)**: Show the triggered data-driven screens (e.g., `repeated_bidder_pairs`, `rotating_winners`, `cover_bid_clustering`, `price_close_to_estimate`) with human-readable explanations.
  - **Isolation Forest Anomaly Drivers (Module 3)**: Show the continuous `anomaly_score` and top contributing features out of the 13 label-free bidding features.
  - **Bid & Vendor Table**: Show bid prices ranked lowest-to-highest, the winning vendor, and any co-bidding cluster badge (e.g., `C4`).
- Emphasize: *No ground-truth label (`is_collusive` or `pattern_type`) appears anywhere in the API or UI.*

---

### Step 3 — Human-in-the-Loop Triage & Case Dossier (~60 seconds)
**Action:**
1. Inside the Evidence Panel's **Auditor Review** section, change **Review Status** from `Unreviewed` to `Escalated`.
2. Type a short auditor note (e.g., *"Recurring cluster C4 bidders with tight spread — refer for bid-file inspection"*) and click **Save Review** (`PATCH /tenders/{tender_id}/review`).
3. Click **Export Case Dossier** (`GET /tenders/{tender_id}/dossier`) and open the downloaded HTML file in a new browser tab.
4. Return to the dashboard and point to (or click) **Export Audit CSV** (`GET /export`).

**Talking Points:**
- Review decisions and notes persist immediately to `data/audit_reviews.db` (SQLite) without mutating the raw procurement CSVs.
- The **Case Dossier** is a self-contained, XSS-escaped, `@media print`-ready HTML audit brief combining tender metadata, triggered red flags, Isolation Forest drivers, ranked bids, cluster membership, and the saved auditor note—ready to print to PDF or attach to an audit file.
- **Export Audit CSV** streams a filtered audit table honoring active `risk_level` and `review_status` filters, with zero label columns.

---

### Step 4 — Vendors Tab & Cross-Tender Drill-Down (~45 seconds)
**Action:**
1. Switch to the **Vendors** tab (`GET /vendors`).
2. Toggle **Suspicious Only** on.
3. Click a flagged vendor to open its Vendor Risk Profile (`GET /vendors/{vendor_id}`), then click one of its **Linked Tenders**.

**Talking Points:**
- Auditors often investigate *who* is repeatedly involved, not just *which* tender was flagged.
- The Vendor Directory surfaces community membership, weighted co-bidding degree, win rate, and flagged-tender exposure.
- Clicking any linked tender jumps straight back to **Tenders & Evidence** with that tender's full Evidence Panel loaded—demonstrating seamless cross-entity drill-down.

---

### Step 5 — Vendor Network Tab (~45 seconds)
**Action:**
1. Switch to the **Vendor Network** tab (`GET /graph`, defaulting to `suspicious_only=true`).
2. Click **Fit View** to center the co-bidding graph.
3. Click a red suspicious cluster node to highlight its neighborhood and inspect its co-bidding details.

**Talking Points:**
- Built with NetworkX (Louvain community detection) on the backend and Cytoscape.js on the frontend.
- Defaults to `suspicious_only=true` (16 nodes, 26 edges, 4 rings on the default dataset) so investigators immediately see dense collusive cliques rather than a 120-vendor hairball, with optional controls to inspect the full graph and filter by `min_weight`.

---

### Step 6 — Analytics Tab & Live Upload Guardrails (~60 seconds)
**Action:**
1. Switch to the **Analytics** tab (`GET /analytics`).
2. Point briefly to the 10-bin **Risk Score Distribution**, **Rule Screen Triggers**, and **Department / Category / District Risk Breakdown** tables (showing flagged rate and flagged estimated spend).
3. Click **Upload Dataset** in the top bar (no need to submit unless asked) to show the multipart upload modal (`POST /upload`).

**Talking Points:**
- Analytics gives audit leadership a macro view of where risk and public spend are concentrated across departments, categories, and districts.
- **Live Upload** accepts any new `tenders.csv`, `bids.csv`, and `vendors.csv`, validates schemas, **explicitly rejects (`HTTP 400`) any file containing `is_collusive` or `pattern_type`**, recomputes Modules 2–4 live, clears stale reviews, and refreshes all four tabs.

---

### Bonus 90-Second Extension — Forensic Novelties Demo
Use this quick add-on whenever the panel asks *"What makes TenderGuard go beyond a standard anomaly dashboard?"*:

1. **Active Learning AI Re-Rank (~20 seconds):** Right after saving an `Escalated` review in Step 3, toggle **AI Re-Rank (Auditor Feedback)** ON in the `Tenders` toolbar (`GET /tenders?use_feedback=true`). Point to the live `1 Escalated · 0 Cleared` pill, the `Adj. Score` column, and the red `+delta` badges boosting unreviewed tenders with high cosine similarity in standardized 13-feature space.
2. **Counterfactual "What-If" Bid Simulator (~25 seconds):** In the open Evidence Panel, expand **What-If Bid Simulator**, check **Drop** on a suspected cover bidder (or lower a bid price), and click **Run Simulation** (`POST /tenders/{tender_id}/simulate`). Show the Before → After banner (`Original Score/Level → Simulated Score/Level`, cleared red flags, and plain-English summary) and note that the live store is completely untouched.
3. **Estimated Public Overcharge / Fiscal Impact (~20 seconds):** Point to the **Est. Flagged Overcharge** KPI card in the top bar (`GET /stats`), the **Fiscal Impact** callout (`Winning Bid` vs. `Competitive Baseline` vs. `Est. Overcharge (+X.X%)`) inside the Evidence Panel, and the **Est. Overcharge** column in the Analytics tab.
4. **Temporal Ring Replay & Win-Rotation Timeline (~25 seconds):** On the **Vendor Network** tab, click **Play** on the **Temporal Ring Replay** bar (`GET /graph?up_to_period=YYYY-Q#`) so the panel watches suspicious rings assemble quarter by quarter, then scroll to **Suspicious Ring Win-Rotation Timeline** (`GET /rings/timeline`) to show alternating color-coded winner pills across chronological tenders.

---

## Part 2: Tough Examiner / Viva Q&A (14 Questions)

### Q1. Why did you use synthetic data instead of real government procurement data?
Real-world public procurement portals do not publish ground-truth collusion labels: cartels are covert, confirmed cases are rare and legally confidential, and unprosecuted tenders cannot safely be assumed clean. Without ground truth, you cannot compute unbiased recall, precision, or false positive rates across collusion types. Module 1 (`tenderguard.data_generator`) solves this by synthesizing realistic multi-department procurement corpora (`500` clean tenders, `120` vendors) with controlled injection of four canonical bid-rigging schemes (`bid_rotation`, `cover_bidding`, `identical_pricing`, `fixed_ring`). We explicitly document the synthetic-to-real gap in Section 5 of `docs/EVALUATION_CHAPTER.md` and design Module 5's `POST /upload` endpoint so agencies can ingest real CSVs directly.

---

### Q2. How do you guarantee zero label leakage?
We enforce four independent anti-leakage controls—and verify them in automated tests:
1. **File isolation:** Ground-truth columns (`is_collusive`, `pattern_type`) are written exclusively to `labels.csv`. Modules 2–5 never read `labels.csv`; only Module 6 (`tenderguard.evaluation`) reads it post-hoc.
2. **Distribution parity & ID shuffling:** Clean and collusive tenders share identical department, category, district, cost, and timeline distributions and are randomly shuffled before sequential `tender_id` assignment.
3. **Label-free features:** All 13 Isolation Forest features are computed strictly from observable tender, bid, and vendor tables.
4. **API enforcement:** `POST /upload` rejects (`HTTP 400`) any CSV containing `is_collusive` or `pattern_type`, and all API responses, CSV exports, and HTML dossiers are tested (`pytest` + `verify_evidence_panel.py`) to confirm those keys never appear.

---

### Q3. Why combine three layers instead of using only rule screens or only ML?
Our 20-run evaluation (4 injection rates × 5 seeds) shows that no single layer dominates across all regimes and collusion patterns:
- **Rules-only (Module 2)** achieves **100.0% ± 0.0%** recall on `bid_rotation`, `cover_bidding`, and `fixed_ring` with audit-defensible explanations, and leads standalone F1 at 20%–30% prevalence (**74.7% ± 3.7%** and **79.9% ± 1.6%**). However, at 5%–10% prevalence its clean FPR spikes (**21.0% ± 7.2%** and **12.8% ± 2.5%**), and it catches only **7.1% ± 4.2%** of `identical_pricing` at 20%.
- **Isolation Forest (Module 3)** outperforms rules-only at realistic low prevalence (5% F1 **50.2% ± 2.9%** vs. **30.2% ± 6.7%**; 10% F1 **61.8% ± 4.6%** vs. **54.4% ± 4.4%**) and lifts `identical_pricing` recall to **40.6% ± 8.7%** when combined at Medium+.
- **Combined fusion** delivers the best F1 at 5% (**57.0% ± 1.5%**) and 10% (**71.4% ± 3.8%**, clean FPR **5.0% ± 1.2%**) and beats `rules_score` in continuous PR-AUC at **all 4/4 rates** (**0.794**, **0.826**, **0.845**, **0.868** vs. **0.709**, **0.814**, **0.831**, **0.860**).
- **Network Graph (Module 4)** adds **100.0% ± 0.0%** `fixed_ring` recall, the highest low-prevalence precision (**77.6% ± 10.8%** at 10%, **1.8% ± 1.0%** FPR), and the visual ring map for investigators.

---

### Q4. Why Isolation Forest instead of a supervised classifier like Random Forest or XGBoost?
In real procurement audits, labeled training data of confirmed bid-rigging cases does not exist at scale, and training a supervised classifier on synthetic labels would simply memorize our generator's exact injection formulas—yielding inflated, non-transferable accuracy. Isolation Forest is **100% unsupervised**: it isolates unusual tenders in 13-dimensional observable feature space without ever seeing a label, so it works out-of-the-box on any newly uploaded agency dataset (`POST /upload`) and generalizes to uncodified pricing anomalies like `identical_pricing`.

---

### Q5. Why does Isolation Forest standalone recall drop to 45.6% at 30% injection?
That drop—from **88.5% ± 3.8%** at 5% injection down to **45.6% ± 1.8%** at 30%—is textbook **unsupervised anomaly masking**. Isolation Forest assumes anomalies are *"few and different."* When 30% of all tenders are collusive, collusive points form dense regions in feature space and require deeper random tree partitions to isolate, lowering their path-length anomaly scores. Notably, in real-world procurement audits, collusion prevalence is typically closer to 5%–10%—the exact regime where Isolation Forest is strongest—and at 30% prevalence Module 2 rule screens compensate cleanly (**79.9% ± 1.6%** F1).

---

### Q6. Why is `identical_pricing` recall only 40.6% at 20% injection?
At 20% injection, Rules-only catches **7.1% ± 4.2%** of `identical_pricing` because none of Module 2's four screens explicitly tests pairwise bid equality. Isolation Forest lifts recall to **39.4% ± 7.0%** standalone and **40.6% ± 8.7%** in Combined (Medium+) via its `log_min_pairwise_price_diff` feature. However, when only one pair of bidders inside a 6–8 bidder tender submits near-identical prices, only 2 of the 13 aggregate tender features are perturbed while the other 11 look normal, diluting multivariate isolation. Adding a dedicated pairwise-price-gap rule screen in Module 2 is the cleanest next step.

---

### Q7. Why does `repeated_bidder_pairs` suffer a 21.0% clean FPR spike at 5% injection?
At 5% injection (`n_clean=500`), only ~6–7 tenders per ring are injected, which shrinks the variance of the pair co-occurrence distribution. Because `repeated_bidder_pairs` uses a data-driven `mean + 3.5σ` threshold, a smaller standard deviation pulls the cutoff down into the tail of random legitimate co-appearances—pushing Rules-only clean FPR to **21.0% ± 7.2%** (F1 **30.2% ± 6.7%**). Importantly, our Combined (`High` only) tier mitigates this cleanly (**6.0% ± 0.5%** FPR, **57.0% ± 1.5%** F1), and future work can add a minimum absolute co-occurrence floor or Poisson/permutation null test.

---

### Q8. Why is Network Graph tender-level recall (45.3% at 20%) lower than vendor-level ring detection?
Because Module 4 operates at the **vendor level**, not the single-tender level. Louvain community detection finds persistent vendor cliques that repeatedly co-bid across multiple tenders: it achieves **100.0% ± 0.0%** recall on `fixed_ring` tenders and **73.1% ± 24.8%** on `bid_rotation` tenders. By contrast, tender-local schemes like `cover_bidding` (**4.5% ± 4.9%** recall) and `identical_pricing` (**2.6% ± 2.7%** recall) do not necessarily form dense multi-tender cliques, so vendor-level clustering intentionally does not flag them. That is why Module 4 is evaluated as a precision-focused ring-discovery layer (**77.6% ± 10.8%** precision and **1.8% ± 1.0%** clean FPR at 10% injection), not a standalone replacement for Modules 2 and 3.

---

### Q9. Why did you use `weighted` fusion + `p99.5` unflagged cutoff instead of `max` fusion?
Two concrete statistical reasons (implemented in `tenderguard/anomaly_detection/combiner.py`):
1. **`weighted` (`0.55` rule + `0.45` anomaly) vs. `max`:** Under `max` fusion, a tender flagged by *both* rules and Isolation Forest can tie with a tender flagged by only one layer—throwing away corroboration evidence. Weighted fusion rewards multi-layer agreement, which is why `combined_risk_score` beats `rules_score` in continuous PR-AUC at **4 out of 4** injection rates (e.g., **0.826** vs. **0.814** at 10%, **0.794** vs. **0.709** at 5%).
2. **`p99.5` unflagged cutoff (`percentile(base_score[~any_flagged], 99.5) + 0.5`):** Using the raw maximum of unflagged tenders makes `medium_cutoff` fragile to a single extreme unflagged outlier, which can artificially inflate the cutoff and compress score separation. Using the 99.5th percentile keeps `medium_cutoff` unsupervised and outlier-resistant, while our score-floor invariant guarantees no flagged tender is ever bucketed as `Low`.

---

### Q10. Does TenderGuard legally prove collusion?
No—and we state this explicitly on the dashboard, in the exported Case Dossier, in `README.md`, and in `docs/EVALUATION_CHAPTER.md`. TenderGuard is strictly an **audit-triage and statistical screening tool**. High risk scores, triggered red flags, Isolation Forest anomaly drivers, and suspicious network clusters identify statistical irregularities that justify prioritizing a tender for human review. Legal proof of bid rigging requires documentary investigation, procurement file inspection, beneficial-ownership checks, and statutory due process by human auditors and competition authorities.

---

### Q11. Why use CSVs for the detection pipeline and SQLite only for auditor reviews?
This separation preserves **module independence, reproducibility, and zero-mutation auditing**:
- Modules 1–4 read immutable CSV tables (`tenders.csv`, `bids.csv`, `vendors.csv`), making every CLI module runnable standalone, easy to inspect, and directly compatible with standard government open-data exports and `POST /upload`.
- Auditor triage state (`review_status`, `auditor_notes`, `updated_at`) is mutable operational state, so Module 5 stores it cleanly in a lightweight local SQLite database (`data/audit_reviews.db`) without touching the source procurement data, and automatically resets stale reviews when a new dataset is uploaded.

---

### Q12. How does TenderGuard behave on locked-down Windows machines if `scikit-learn` DLLs are blocked?
In `tenderguard/anomaly_detection/isolation_forest.py`, we wrap `sklearn.ensemble.IsolationForest` with a verified **pure-NumPy fallback implementing the exact Liu, Ting, and Zhou (2008) Isolation Forest algorithm** (including BST average path length $c(n)$, recursive Isolation Trees, and identical `fit` / `score_samples` / `decision_function` / `predict` interface). If importing `scikit-learn` fails due to enterprise Windows Application Control / DLL blocks, TenderGuard logs a clear notice and seamlessly falls back to `numpy_fallback` without crashing. All formal benchmark runs in `reports/evaluation/` used the primary `sklearn` backend, and the NumPy fallback is independently unit-tested for path-length accuracy, determinism, and outlier separation (`tests/test_anomaly_detection.py`).

---

### Q13. How does Active Learning Re-Ranking (`use_feedback=true`) learn from auditors without touching `labels.csv`?
Implemented in `tenderguard/api/feedback_ranker.py`, it uses **only** the 13 observable, label-free Module 3 features (`FEATURE_COLUMNS`, z-score standardized) and the human auditor's live SQLite review decisions (`Escalated` = positive feedback, `Cleared` = negative feedback). For each tender, it computes leave-one-out cosine similarity to the standardized `Escalated` and `Cleared` centroids (excluding the tender itself), applies a bounded `feedback_delta` capped to `[-15.0, +15.0]` so feedback refines queue priority without overriding extreme base risk scores, and attaches a transparent `feedback_reason` (e.g., *"Similar to 2 Escalated tender(s) (cosine=0.84)"*). Ground-truth `labels.csv` is never read.

---

### Q14. How does the Fiscal Impact Estimator compute public overcharge without knowing which tenders are truly clean?
Implemented in `tenderguard/api/fiscal_impact.py`, it constructs a purely **unsupervised empirical competitive baseline** using only tenders predicted as `risk_level == "Low"` by Module 3—never `labels.csv`. It computes the median `win_price / estimated_cost` ratio hierarchically: `(category, district)` when group size ≥ 5, falling back to `category` (≥ 5), and finally the global `Low`-risk median. Each tender's `estimated_overcharge` is `max(0.0, win_price - estimated_cost * baseline_ratio)`, giving auditors an immediately interpretable, leak-free estimate of financial exposure across `/stats`, `/tenders`, `/analytics`, `/export`, and the HTML Case Dossier.
