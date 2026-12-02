# Evaluation & Methodology

## 1. Abstract

Collusive bidding in public procurement—including bid rotation, cover bidding, identical pricing, and persistent vendor rings—erodes fiscal integrity yet remains difficult to audit at scale due to covert coordination and the absence of labeled ground truth. **TenderGuard** addresses this challenge through a three-layer, explainable audit-triage architecture combining domain rule screens (Module 2), unsupervised Isolation Forest anomaly detection over 13 label-free features (Module 3), and weighted co-bidding network community detection via Louvain clustering (Module 4). To benchmark performance without data leakage, we evaluate the full pipeline under a strict zero-label-leakage protocol across 20 independent synthetic procurement datasets spanning four collusion injection rates (5%, 10%, 20%, and 30%) and five random seeds (`n_clean=500`, 120 vendors). At the primary realistic 10% injection benchmark, the combined High-risk tier achieves **71.4% ± 3.8% F1** (**64.5% ± 5.8%** precision, **80.4% ± 3.3%** recall, and **5.0% ± 1.2%** clean false positive rate), outperforming standalone rules (**54.4% ± 4.4% F1**) and standalone Isolation Forest (**61.8% ± 4.6% F1**), while the continuous `risk_score` improves Average Precision (**0.826 ± 0.021**) over rules alone (**0.814 ± 0.025**) across all four tested prevalence regimes.

---

## 2. Experimental Setup & Anti-Leakage Protocol

### 2.1 Motivation for Controlled Synthetic Benchmarking

Empirical evaluation of bid-rigging detectors on real-world public procurement registries is fundamentally constrained by label scarcity: confirmed cartel cases are rare, legally confidential, and typically uncovered years after award, while unprosecuted tenders cannot be assumed clean. Consequently, supervised training is infeasible and real-world datasets cannot yield unbiased recall or false positive rate (FPR) estimates. To overcome this limitation without sacrificing methodological rigor, TenderGuard Module 1 (`tenderguard.data_generator`) synthesizes realistic multi-department procurement corpora (`tenders.csv`, `bids.csv`, and `vendors.csv`) with controlled injection of four canonical collusion schemes recognized by competition authorities:

1. **`bid_rotation`**: A recurring subset of vendors coordinates turns winning successive tenders while non-winning ring members submit higher losing bids.
2. **`cover_bidding`**: Complementary bidders submit artificially inflated or tightly clustered losing bids above a designated winner to create the appearance of competition.
3. **`identical_pricing`**: Two or more bidders submit suspiciously close or near-identical bid amounts within the same tender, violating expected independent cost dispersion.
4. **`fixed_ring`**: A persistent clique of vendors repeatedly co-bids together across multiple tenders, creating a dense community structure in the co-bidding graph.

Each dataset comprises `500` clean baseline tenders and `120` vendors, with collusive tenders injected in an equal 25% mix across the four patterns.

### 2.2 Zero-Label-Leakage Protocol

A common pitfall in synthetic anomaly detection benchmarks is inadvertent metadata or label leakage, where generation artifacts allow detectors to separate synthetic anomalies trivially. TenderGuard enforces four structural anti-leakage controls:

- **Physical file separation**: Ground-truth annotations (`is_collusive` and `pattern_type`) are written exclusively to `labels.csv`. Detection modules (Modules 2–4) and the operational API/dashboard (Module 5) never read `labels.csv`; labels are consumed strictly post-hoc by Module 6 (`tenderguard.evaluation`).
- **Distribution parity and randomized identifiers**: Clean and collusive tenders are drawn from identical department, category, district, cost, and timeline distributions, and are randomly shuffled before sequential `tender_id` assignment so no identifier ordering or metadata cue correlates with collusion.
- **Label-free feature engineering**: All 13 features used by the Module 3 Isolation Forest are derived solely from observable tender, bid, and vendor tables.
- **API ingestion guardrails**: The FastAPI upload endpoint (`POST /upload`) explicitly rejects (`HTTP 400`) any uploaded CSV containing `is_collusive` or `pattern_type`, and all audit endpoints (`/tenders`, `/vendors`, `/graph`, `/stats`, `/analytics`, `/export`, `/tenders/{tender_id}/dossier`) exclude ground-truth fields.

### 2.3 Multi-Seed Evaluation Design

To measure both central tendency and variance across prevalence regimes, Module 6 executes a **20-run full-pipeline sweep**:

- **Injection rates**: `5%`, `10%`, `20%`, and `30%` collusion prevalence relative to `n_clean=500`.
- **Random seeds**: `[42, 101, 202, 303, 404]` (five independent synthetic datasets per rate).
- **Isolation Forest backend**: `sklearn` (`scikit-learn` Isolation Forest, with a verified pure-NumPy Liu et al. 2008 fallback tested in the unit suite).
- **Metrics**: For each detector and operating tier, we report Mean ± 1 Standard Deviation across the five seeds for Precision, Recall, F1, Clean FPR, and continuous Average Precision (PR-AUC). For per-pattern analysis, pattern-vs-clean precision is defined as $\mathrm{TP}_p / (\mathrm{TP}_p + \mathrm{FP}_{\text{clean}})$, measuring how cleanly each detector separates pattern $p$ from clean tenders.

---

## 3. Quantitative Results

### 3.1 Primary Realistic Benchmark (10% Injection Rate)

In real-world procurement audits, collusive tenders typically represent a minority of overall contract volume. Accordingly, we designate the **10% injection rate** as our primary realistic benchmark. Table 1 summarizes detector performance across all five seeds.

**Table 1: Overall Detector Performance at 10% Injection Rate (Mean ± 1 Std, 5 Seeds)**

| Detector | Precision | Recall | F1 | Clean FPR |
| --- | ---: | ---: | ---: | ---: |
| Rules-only (Module 2) | 41.5% ± 4.7% | 79.6% ± 2.4% | 54.4% ± 4.4% | 12.8% ± 2.5% |
| Isolation Forest alone | 50.9% ± 3.8% | 78.6% ± 6.1% | 61.8% ± 4.6% | 8.5% ± 0.8% |
| Combined (Medium+) | 33.8% ± 3.5% | **87.9% ± 3.4%** | 48.8% ± 4.0% | 19.5% ± 2.7% |
| **Combined (High only)** | 64.5% ± 5.8% | 80.4% ± 3.3% | **71.4% ± 3.8%** | 5.0% ± 1.2% |
| Network Graph clusters | **77.6% ± 10.8%** | 50.7% ± 1.0% | 61.1% ± 2.9% | **1.8% ± 1.0%** |

At 10% prevalence, **Combined (High only)** achieves the strongest overall balance (**71.4% ± 3.8% F1**), outperforming Rules-only by **+17.0 percentage points** and standalone Isolation Forest by **+9.6 percentage points**, while cutting clean FPR from **12.8% ± 2.5%** (Rules-only) down to **5.0% ± 1.2%**. For broad screening where auditors prioritize maximum coverage over queue brevity, **Combined (Medium+)** lifts recall to **87.9% ± 3.4%** at the cost of a **19.5% ± 2.7%** clean FPR. Meanwhile, **Network Graph clusters** deliver the highest precision (**77.6% ± 10.8%**) and lowest clean FPR (**1.8% ± 1.0%**), making them ideal for high-confidence ring investigations.

### 3.2 Prevalence Robustness Checks (5%, 20%, and 30% Injection Rates)

To assess sensitivity to cartel prevalence, Tables 2–4 report performance at low (5%), moderate (20%), and high (30%) injection rates, complemented by Figure 1.

**Table 2: Overall Detector Performance at 5% Injection Rate (Mean ± 1 Std)**

| Detector | Precision | Recall | F1 | Clean FPR |
| --- | ---: | ---: | ---: | ---: |
| Rules-only (Module 2) | 18.6% ± 5.2% | 85.4% ± 4.2% | 30.2% ± 6.7% | 21.0% ± 7.2% |
| Isolation Forest alone | 35.1% ± 2.6% | 88.5% ± 3.8% | 50.2% ± 2.9% | 8.6% ± 0.9% |
| Combined (Medium+) | 15.7% ± 3.4% | **93.1% ± 3.2%** | 26.8% ± 4.8% | 27.1% ± 7.0% |
| **Combined (High only)** | 42.6% ± 1.0% | 86.2% ± 5.8% | **57.0% ± 1.5%** | 6.0% ± 0.5% |
| Network Graph clusters | **66.6% ± 30.6%** | 40.8% ± 16.2% | 43.8% ± 5.8% | **2.1% ± 1.9%** |

**Table 3: Overall Detector Performance at 20% Injection Rate (Mean ± 1 Std)**

| Detector | Precision | Recall | F1 | Clean FPR |
| --- | ---: | ---: | ---: | ---: |
| Rules-only (Module 2) | 72.8% ± 6.7% | 77.0% ± 1.0% | **74.7% ± 3.7%** | 7.4% ± 2.5% |
| Isolation Forest alone | 65.1% ± 4.1% | 60.5% ± 5.5% | 62.7% ± 4.6% | 8.1% ± 0.9% |
| Combined (Medium+) | 60.3% ± 4.4% | **85.3% ± 2.2%** | 70.6% ± 3.3% | 14.2% ± 2.6% |
| Combined (High only) | **86.8% ± 1.9%** | 65.4% ± 1.3% | 74.6% ± 1.5% | **2.5% ± 0.4%** |
| Network Graph clusters | 63.3% ± 8.0% | 45.3% ± 5.2% | 52.6% ± 5.1% | 6.7% ± 2.1% |

**Table 4: Overall Detector Performance at 30% Injection Rate (Mean ± 1 Std)**

| Detector | Precision | Recall | F1 | Clean FPR |
| --- | ---: | ---: | ---: | ---: |
| Rules-only (Module 2) | 81.8% ± 2.8% | 78.0% ± 0.9% | **79.9% ± 1.6%** | 7.4% ± 1.3% |
| Isolation Forest alone | 67.2% ± 3.0% | 45.6% ± 1.8% | 54.3% ± 1.6% | 9.6% ± 1.4% |
| Combined (Medium+) | 69.6% ± 2.3% | **84.6% ± 1.2%** | 76.3% ± 1.5% | 15.9% ± 1.7% |
| Combined (High only) | **92.6% ± 2.9%** | 46.5% ± 1.4% | 61.9% ± 1.9% | **1.6% ± 0.6%** |
| Network Graph clusters | 73.8% ± 10.9% | 44.2% ± 7.2% | 54.3% ± 3.2% | 7.7% ± 5.1% |

![F1 and Clean FPR vs Injection Rate](../reports/evaluation/f1_and_fpr_by_rate.png)

*Figure 1: F1 score and clean False Positive Rate across 5%–30% collusion injection rates (5-seed mean ± 1 std).*

Two clear regime shifts emerge across prevalence levels. At realistic low prevalence (**5%–10%**), **Combined (High only)** dominates on F1 (**57.0% ± 1.5%** at 5%, **71.4% ± 3.8%** at 10%) because standalone rules experience elevated clean FPR (**21.0% ± 7.2%** at 5%, **12.8% ± 2.5%** at 10%). At higher prevalence (**20%–30%**), Rules-only stabilizes at **7.4%** clean FPR and attains the highest single-tier F1 (**74.7% ± 3.7%** at 20%, **79.9% ± 1.6%** at 30%), while **Combined (High only)** shifts into an ultra-high-precision triage queue (**86.8% ± 1.9%** precision at **2.5% ± 0.4%** FPR at 20%; **92.6% ± 2.9%** precision at **1.6% ± 0.6%** FPR at 30%). Table 5 illustrates how auditors can further tune the continuous `risk_score` cutoff at 20% injection to trade recall for near-zero false alarms.

**Table 5: Selected `risk_score` Threshold Operating Points (20% Injection Rate)**

| `risk_score` Threshold | Precision | Recall | F1 | Clean FPR |
| ---: | ---: | ---: | ---: | ---: |
| `>= 30` | 68.7% ± 4.5% | 82.1% ± 4.3% | 74.6% ± 1.8% | 9.5% ± 2.4% |
| `>= 40` | 85.4% ± 4.7% | 69.8% ± 7.6% | 76.4% ± 3.2% | 3.1% ± 1.3% |
| `>= 50` | 94.1% ± 2.9% | 44.8% ± 8.0% | 60.2% ± 6.9% | 0.8% ± 0.5% |
| `>= 60` | 97.3% ± 1.6% | 23.0% ± 5.5% | 37.0% ± 7.0% | 0.2% ± 0.1% |
| `>= 70` | 100.0% ± 0.0% | 5.3% ± 4.8% | 9.7% ± 8.5% | 0.0% ± 0.0% |
| `>= 80` | 100.0% ± 0.0% | 0.0% ± 0.0% | 0.0% ± 0.0% | 0.0% ± 0.0% |

### 3.3 Continuous Score Ranking Quality (PR-AUC)

Threshold-dependent buckets (`Medium+`, `High only`) reflect specific operating points, whereas procurement auditors typically inspect tenders in descending order of risk score until review capacity is exhausted. Table 6 and Figure 2 evaluate threshold-free ranking quality via Average Precision (PR-AUC).

**Table 6: Continuous Score Ranking Quality — Average Precision / PR-AUC (Mean ± 1 Std)**

| Injection Rate | **Combined `risk_score` AP** | Rules-only Score AP | Isolation Forest `anomaly_score` AP |
| ---: | ---: | ---: | ---: |
| **5%** | **0.794 ± 0.036** | 0.709 ± 0.082 | 0.527 ± 0.059 |
| **10%** | **0.826 ± 0.021** | 0.814 ± 0.025 | 0.599 ± 0.045 |
| **20%** | **0.845 ± 0.018** | 0.831 ± 0.009 | 0.623 ± 0.035 |
| **30%** | **0.868 ± 0.017** | 0.860 ± 0.016 | 0.613 ± 0.027 |

![Precision-Recall Curves](../reports/evaluation/precision_recall_curves.png)

*Figure 2: Precision-Recall curves comparing Combined `risk_score`, Rules-only score, and Isolation Forest `anomaly_score`.*

Crucially, **`combined_risk_score` outperforms `rules_score` in Average Precision at all 4 out of 4 tested injection rates**, with the largest margin at 5% prevalence (**0.794 ± 0.036** vs. **0.709 ± 0.082**, a **+0.085 AP** gain and more than a 2× reduction in across-seed standard deviation). This confirms that weighted fusion of rule signals and unsupervised anomaly scores consistently improves audit-queue ordering regardless of the chosen triage cutoff.

### 3.4 Per-Pattern Recall & Pattern-vs-Clean F1 Analysis

Aggregate metrics can mask pattern-specific blind spots. Tables 7 and 8 (visualized in Figure 3) disaggregate recall and pattern-vs-clean F1 across all four injected collusion schemes at the 20% injection rate.

**Table 7: Recall by Collusion Pattern at 20% Injection Rate (Mean ± 1 Std)**

| Detector | `bid_rotation` | `cover_bidding` | `identical_pricing` | `fixed_ring` |
| --- | ---: | ---: | ---: | ---: |
| Rules-only (Module 2) | 100.0% ± 0.0% | 100.0% ± 0.0% | 7.1% ± 4.2% | 100.0% ± 0.0% |
| Isolation Forest alone | 95.6% ± 4.7% | 11.6% ± 5.4% | 39.4% ± 7.0% | 94.2% ± 11.3% |
| Combined (Medium+) | 100.0% ± 0.0% | 100.0% ± 0.0% | **40.6% ± 8.7%** | 100.0% ± 0.0% |
| Combined (High only) | 100.0% ± 0.0% | 53.5% ± 9.0% | 9.0% ± 6.2% | 98.1% ± 4.3% |
| Network Graph clusters | 73.1% ± 24.8% | 4.5% ± 4.9% | 2.6% ± 2.7% | **100.0% ± 0.0%** |

**Table 8: Pattern-vs-Clean F1 by Collusion Pattern at 20% Injection Rate (Mean ± 1 Std)**

| Detector | `bid_rotation` | `cover_bidding` | `identical_pricing` | `fixed_ring` |
| --- | ---: | ---: | ---: | ---: |
| Rules-only (Module 2) | 64.3% ± 7.7% | 63.5% ± 7.7% | 6.4% ± 4.1% | 63.5% ± 7.7% |
| Isolation Forest alone | 59.5% ± 3.7% | 9.6% ± 4.2% | **29.1% ± 4.7%** | 58.1% ± 7.1% |
| Combined (Medium+) | 47.8% ± 4.4% | 47.0% ± 4.4% | 22.1% ± 5.1% | 47.0% ± 4.4% |
| Combined (High only) | **83.8% ± 2.0%** | **55.2% ± 8.1%** | 11.8% ± 7.3% | **82.4% ± 3.6%** |
| Network Graph clusters | 52.3% ± 14.8% | 4.0% ± 4.1% | 2.4% ± 2.4% | 65.5% ± 7.3% |

![Per-Pattern Recall Comparison](../reports/evaluation/pattern_recall_comparison.png)

*Figure 3: Per-pattern recall across detectors at the 20% injection rate.*

The per-pattern breakdown reveals stark structural complementarity:
- Rules-only captures **100.0% ± 0.0%** of `bid_rotation`, `cover_bidding`, and `fixed_ring` tenders, but catches only **7.1% ± 4.2%** of `identical_pricing` tenders because none of the four Module 2 screens explicitly tests pairwise bid equality.
- Isolation Forest detects **39.4% ± 7.0%** of `identical_pricing` tenders (driven primarily by its `log_min_pairwise_price_diff` feature) while also capturing **95.6% ± 4.7%** of `bid_rotation` and **94.2% ± 11.3%** of `fixed_ring` tenders; however, it catches only **11.6% ± 5.4%** of `cover_bidding`.
- Fusing both layers in **Combined (Medium+)** preserves **100.0% ± 0.0%** recall across `bid_rotation`, `cover_bidding`, and `fixed_ring` while lifting `identical_pricing` recall from **7.1% ± 4.2%** to **40.6% ± 8.7%** (**+33.5 percentage points**), raising overall recall from **77.0% ± 1.0%** to **85.3% ± 2.2%**.
- At **Combined (High only)**, pattern-vs-clean F1 jumps to **83.8% ± 2.0%** for `bid_rotation` and **82.4% ± 3.6%** for `fixed_ring` because requiring corroboration suppresses clean false positives.

---

## 4. Layer-by-Layer Justification

A central design question in multi-module audit systems is whether each added layer earns its operational complexity. Our 20-run evaluation establishes a distinct, non-redundant role for every layer in TenderGuard:

### 4.1 Layer 1 — Domain Rule Screens (Module 2)

Module 2 implements four transparent, data-driven screens (`repeated_bidder_pairs`, `rotating_winners`, `cover_bid_clustering`, and `price_close_to_estimate`). Its primary value is **audit-defensible explainability and complete coverage of codified schemes**: it achieves **100.0% ± 0.0%** recall on `bid_rotation`, `cover_bidding`, and `fixed_ring` at 20% injection and delivers the highest standalone F1 at moderate-to-high prevalence (**74.7% ± 3.7%** at 20%, **79.9% ± 1.6%** at 30%). Every flag directly maps to a human-readable red flag in the Evidence Panel and Case Dossier (e.g., exact co-bidding pair counts or cover-bid spread ratios), which auditors can cite when opening formal inquiries.

### 4.2 Layer 2 — Unsupervised Isolation Forest (Module 3)

Module 3 contributes three capabilities that rule screens alone cannot provide:
1. **Resilience at realistic low prevalence (5%–10%)**: At 5% injection, standalone Isolation Forest outperforms rules-only by **+20.0 percentage points** on F1 (**50.2% ± 2.9%** vs. **30.2% ± 6.7%**) with less than half the clean FPR (**8.6% ± 0.9%** vs. **21.0% ± 7.2%**); at 10% injection, it again beats rules-only (**61.8% ± 4.6%** vs. **54.4% ± 4.4%** F1).
2. **Safety net for uncodified anomalies**: Because Isolation Forest operates over 13 label-free bidding features without hard-coded scheme assumptions, it lifts `identical_pricing` recall by **+33.5 percentage points** when combined at Medium+ (**7.1% ± 4.2%** → **40.6% ± 8.7%** at 20% injection).
3. **Superior continuous ranking**: Weighted fusion of rule signals and Isolation Forest anomaly scores improves PR-AUC over rules-only at **all four** tested prevalence rates (Table 6), directly improving top-$k$ audit prioritization.

### 4.3 Layer 3 — Co-Bidding Network Graph (Module 4) and the Vendor- vs. Tender-Level Distinction

Evaluating Module 4 solely by overall tender-level recall (**40.8% ± 16.2%** at 5%, **50.7% ± 1.0%** at 10%, **45.3% ± 5.2%** at 20%, **44.2% ± 7.2%** at 30%) would misinterpret its architectural purpose. Unlike Modules 2 and 3—which score individual tenders—Module 4 constructs a **vendor-level** weighted co-bidding graph and applies Louvain community detection to isolate persistent vendor rings.

This distinction between **vendor-level** and **tender-level** detection explains both its apparent recall ceiling and its unique investigative strength:
- Schemes driven by persistent multi-tender coalitions—`fixed_ring` (**100.0% ± 0.0%** recall) and recurring `bid_rotation` cliques (**73.1% ± 24.8%** recall)—form dense, high-modularity subgraphs that Louvain cleanly extracts.
- Conversely, tender-local pricing anomalies such as `cover_bidding` (**4.5% ± 4.9%** recall) or `identical_pricing` (**2.6% ± 2.7%** recall) need not involve repeated multi-tender cliques, so vendor-level clustering rightly leaves them to Modules 2 and 3.
- In exchange for this narrower scope, Network Graph clusters deliver the **highest precision and lowest clean FPR at low prevalence** (**66.6% ± 30.6%** precision / **2.1% ± 1.9%** FPR at 5%; **77.6% ± 10.8%** precision / **1.8% ± 1.0%** FPR at 10%) and power the interactive Cytoscape.js Vendor Network view, allowing investigators to trace shared ownership, ring membership, and cross-tender exposure at a glance.

---

## 5. Honest Limitations & Future Work

Rigorous evaluation requires documenting failure modes as transparently as strengths. Five limitations bound the current system and motivate concrete future work:

1. **Synthetic vs. Real-World Procurement Data Gap**: All quantitative benchmarks in this chapter are measured on synthetic procurement corpora generated by Module 1. Real-world public procurement registries introduce confounders not modeled here—including incomplete or missing bid records, legitimate joint-venture/consortium bids, framework agreements with pre-qualified supplier pools, and regional monopolies where repeated co-bidding reflects genuine market concentration rather than collusion. Operational deployment will require domain-specific threshold calibration and historical baseline validation on agency data.
2. **Small-Sample FPR Spike in `repeated_bidder_pairs` at 5% Injection**: At 5% prevalence, small collusive rings shrink the standard deviation of the pair co-occurrence distribution, pulling the data-driven `mean + 3.5σ` cutoff downward into random co-appearances. This raises Rules-only clean FPR to **21.0% ± 7.2%** (F1 **30.2% ± 6.7%**) and Combined (Medium+) clean FPR to **27.1% ± 7.0%**. At low prevalence, auditors should rely on **Combined (High only)** (**6.0% ± 0.5%** FPR, **57.0% ± 1.5%** F1). Future work should enforce a minimum absolute co-occurrence floor or replace the Gaussian `z`-threshold with a Poisson/permutation null model for sparse co-bidding matrices.
3. **Isolation Forest Anomaly Masking at High Prevalence (30% Injection)**: As collusion prevalence increases from 5% to 30%, standalone Isolation Forest recall drops monotonically from **88.5% ± 3.8%** to **45.6% ± 1.8%**. This reflects classic unsupervised anomaly masking: when nearly one-third of all tenders are collusive, anomalous points cease to be rare in feature space and require deeper tree splits to isolate. Future work can mitigate masking via subsampling-adjusted scoring or semi-supervised active learning that incorporates human auditor review labels (`Escalated` vs. `Cleared`) persisted in Module 5's SQLite review store.
4. **`identical_pricing` Recall Ceiling**: Although Isolation Forest improves `identical_pricing` recall from **7.1% ± 4.2%** (Rules-only) to **40.6% ± 8.7%** (Combined Medium+) at 20% injection—and **9.0% ± 6.2%** at Combined (High only)—a majority of `identical_pricing` cases still evade detection. Because a single near-identical bid pair within a multi-bidder tender perturbs only 2 of the 13 aggregate features (`log_min_pairwise_price_diff` and closely related spread features), multivariate isolation dilutes the signal. Adding a dedicated pairwise-price-gap rule screen to Module 2 is the most direct architectural improvement.
5. **Explicit Scope Boundary (Audit Triage, Not Legal Proof)**: TenderGuard is designed strictly as an **audit-triage and statistical screening tool**, not a legal adjudication engine. High risk scores, triggered rule screens, Isolation Forest anomaly drivers, and suspicious network clusters indicate statistical irregularities warranting human review—they do **not** constitute legal proof of bid rigging, cartel formation, or criminal collusion. Final determinations must always rest on human investigators examining primary procurement records, communications, beneficial ownership registries, and statutory due process.
