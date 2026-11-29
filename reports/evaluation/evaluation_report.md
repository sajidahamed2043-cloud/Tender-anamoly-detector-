# TenderGuard Module 6 — Formal Multi-Seed Evaluation Report

## 1. Experimental Setup

- **Base clean tenders per run:** `500` (120 vendors, equal 25% mix across `bid_rotation`, `cover_bidding`, `identical_pricing`, `fixed_ring`)
- **Collusion injection rates tested:** `5%`, `10%`, `20%`, `30%`
- **Random seeds per rate:** `[42, 101, 202, 303, 404]` (5 independent datasets per rate; 20 full pipeline runs total)
- **Active Isolation Forest backend:** `sklearn`
- **Label isolation:** Detection modules (Modules 2–4) never read `labels.csv`; labels are used strictly for post-hoc evaluation.
- **Per-pattern precision definition:** Pattern-vs-clean precision `TP_p / (TP_p + FP_clean)`, measuring how cleanly each detector separates pattern `p` from clean tenders.

---

## 2. Overall Performance Across Injection Rates (Mean ± 1 Std)

### Injection Rate: 5%

| Detector | Precision | Recall | F1 | Clean FPR |
| --- | ---: | ---: | ---: | ---: |
| Rules-only (Module 2) | 18.6% ± 5.2% | 85.4% ± 4.2% | 30.2% ± 6.7% | 21.0% ± 7.2% |
| Isolation Forest alone | 35.1% ± 2.6% | 88.5% ± 3.8% | 50.2% ± 2.9% | 8.6% ± 0.9% |
| Combined (Medium+) | 15.7% ± 3.4% | 93.1% ± 3.2% | 26.8% ± 4.8% | 27.1% ± 7.0% |
| Combined (High only) | 42.6% ± 1.0% | 86.2% ± 5.8% | 57.0% ± 1.5% | 6.0% ± 0.5% |
| Network Graph clusters | 66.6% ± 30.6% | 40.8% ± 16.2% | 43.8% ± 5.8% | 2.1% ± 1.9% |

### Injection Rate: 10%

| Detector | Precision | Recall | F1 | Clean FPR |
| --- | ---: | ---: | ---: | ---: |
| Rules-only (Module 2) | 41.5% ± 4.7% | 79.6% ± 2.4% | 54.4% ± 4.4% | 12.8% ± 2.5% |
| Isolation Forest alone | 50.9% ± 3.8% | 78.6% ± 6.1% | 61.8% ± 4.6% | 8.5% ± 0.8% |
| Combined (Medium+) | 33.8% ± 3.5% | 87.9% ± 3.4% | 48.8% ± 4.0% | 19.5% ± 2.7% |
| Combined (High only) | 64.5% ± 5.8% | 80.4% ± 3.3% | 71.4% ± 3.8% | 5.0% ± 1.2% |
| Network Graph clusters | 77.6% ± 10.8% | 50.7% ± 1.0% | 61.1% ± 2.9% | 1.8% ± 1.0% |

### Injection Rate: 20%

| Detector | Precision | Recall | F1 | Clean FPR |
| --- | ---: | ---: | ---: | ---: |
| Rules-only (Module 2) | 72.8% ± 6.7% | 77.0% ± 1.0% | 74.7% ± 3.7% | 7.4% ± 2.5% |
| Isolation Forest alone | 65.1% ± 4.1% | 60.5% ± 5.5% | 62.7% ± 4.6% | 8.1% ± 0.9% |
| Combined (Medium+) | 60.3% ± 4.4% | 85.3% ± 2.2% | 70.6% ± 3.3% | 14.2% ± 2.6% |
| Combined (High only) | 86.8% ± 1.9% | 65.4% ± 1.3% | 74.6% ± 1.5% | 2.5% ± 0.4% |
| Network Graph clusters | 63.3% ± 8.0% | 45.3% ± 5.2% | 52.6% ± 5.1% | 6.7% ± 2.1% |

### Injection Rate: 30%

| Detector | Precision | Recall | F1 | Clean FPR |
| --- | ---: | ---: | ---: | ---: |
| Rules-only (Module 2) | 81.8% ± 2.8% | 78.0% ± 0.9% | 79.9% ± 1.6% | 7.4% ± 1.3% |
| Isolation Forest alone | 67.2% ± 3.0% | 45.6% ± 1.8% | 54.3% ± 1.6% | 9.6% ± 1.4% |
| Combined (Medium+) | 69.6% ± 2.3% | 84.6% ± 1.2% | 76.3% ± 1.5% | 15.9% ± 1.7% |
| Combined (High only) | 92.6% ± 2.9% | 46.5% ± 1.4% | 61.9% ± 1.9% | 1.6% ± 0.6% |
| Network Graph clusters | 73.8% ± 10.9% | 44.2% ± 7.2% | 54.3% ± 3.2% | 7.7% ± 5.1% |

---

## 3. Continuous Score Ranking Quality (Average Precision / PR-AUC)

| Injection Rate | Combined `risk_score` AP | Rules-only Score AP | Isolation Forest `anomaly_score` AP |
| ---: | ---: | ---: | ---: |
| 5% | 0.794 ± 0.036 | 0.709 ± 0.082 | 0.527 ± 0.059 |
| 10% | 0.826 ± 0.021 | 0.814 ± 0.025 | 0.599 ± 0.045 |
| 20% | 0.845 ± 0.018 | 0.831 ± 0.009 | 0.623 ± 0.035 |
| 30% | 0.868 ± 0.017 | 0.860 ± 0.016 | 0.613 ± 0.027 |

### Selected `risk_score` Threshold Operating Points (20% Injection Rate)

| `risk_score` Threshold | Precision | Recall | F1 | Clean FPR |
| ---: | ---: | ---: | ---: | ---: |
| >= 30 | 68.7% ± 4.5% | 82.1% ± 4.3% | 74.6% ± 1.8% | 9.5% ± 2.4% |
| >= 40 | 85.4% ± 4.7% | 69.8% ± 7.6% | 76.4% ± 3.2% | 3.1% ± 1.3% |
| >= 50 | 94.1% ± 2.9% | 44.8% ± 8.0% | 60.2% ± 6.9% | 0.8% ± 0.5% |
| >= 60 | 97.3% ± 1.6% | 23.0% ± 5.5% | 37.0% ± 7.0% | 0.2% ± 0.1% |
| >= 70 | 100.0% ± 0.0% | 5.3% ± 4.8% | 9.7% ± 8.5% | 0.0% ± 0.0% |
| >= 80 | 100.0% ± 0.0% | 0.0% ± 0.0% | 0.0% ± 0.0% | 0.0% ± 0.0% |

---

## 4. Per-Pattern Breakdown at 20% Injection Rate (Mean ± 1 Std)

### Recall by Pattern

| Detector | `bid_rotation` | `cover_bidding` | `identical_pricing` | `fixed_ring` |
| --- | ---: | ---: | ---: | ---: |
| Rules-only (Module 2) | 100.0% ± 0.0% | 100.0% ± 0.0% | 7.1% ± 4.2% | 100.0% ± 0.0% |
| Isolation Forest alone | 95.6% ± 4.7% | 11.6% ± 5.4% | 39.4% ± 7.0% | 94.2% ± 11.3% |
| Combined (Medium+) | 100.0% ± 0.0% | 100.0% ± 0.0% | 40.6% ± 8.7% | 100.0% ± 0.0% |
| Combined (High only) | 100.0% ± 0.0% | 53.5% ± 9.0% | 9.0% ± 6.2% | 98.1% ± 4.3% |
| Network Graph clusters | 73.1% ± 24.8% | 4.5% ± 4.9% | 2.6% ± 2.7% | 100.0% ± 0.0% |

### Pattern-vs-Clean F1 by Pattern

| Detector | `bid_rotation` | `cover_bidding` | `identical_pricing` | `fixed_ring` |
| --- | ---: | ---: | ---: | ---: |
| Rules-only (Module 2) | 64.3% ± 7.7% | 63.5% ± 7.7% | 6.4% ± 4.1% | 63.5% ± 7.7% |
| Isolation Forest alone | 59.5% ± 3.7% | 9.6% ± 4.2% | 29.1% ± 4.7% | 58.1% ± 7.1% |
| Combined (Medium+) | 47.8% ± 4.4% | 47.0% ± 4.4% | 22.1% ± 5.1% | 47.0% ± 4.4% |
| Combined (High only) | 83.8% ± 2.0% | 55.2% ± 8.1% | 11.8% ± 7.3% | 82.4% ± 3.6% |
| Network Graph clusters | 52.3% ± 14.8% | 4.0% ± 4.1% | 2.4% ± 2.4% | 65.5% ± 7.3% |

---

## 5. Visualizations

- ![F1 and Clean FPR vs Injection Rate](f1_and_fpr_by_rate.png)
- ![Per-Pattern Recall Comparison](pattern_recall_comparison.png)
- ![Precision-Recall Curves](precision_recall_curves.png)

---

## 6. Key Findings & Defensible Case for Each Layer

### Where the Combined System Clearly Beats Rules-Only
- **Higher recall on unmodeled pricing anomalies (`identical_pricing`):** At 20% injection, rules-only catches only **7.1% ± 4.2%** of `identical_pricing` tenders, whereas Combined (Medium+) raises this to **40.6% ± 8.7%** (driven by Isolation Forest's `log_min_pairwise_price_diff` feature) and lifts overall recall from **77.0% ± 1.0%** to **85.3% ± 2.2%**.
- **Superior F1 and lower FPR at realistic low injection rates (5%–10%):** At 5% injection, rules-only suffers elevated clean FPR (**21.0% ± 7.2%**, F1 **30.2% ± 6.7%**) because small rings reduce the pair-cooccurrence distribution's standard deviation, lowering the `mean + 3.5σ` cutoff. By contrast, Isolation Forest alone achieves **50.2% ± 2.9%** F1 at **8.6% ± 0.9%** FPR, and Combined (`High` only) achieves **57.0% ± 1.5%** F1 at **6.0% ± 0.5%** FPR — beating rules-only on both precision and F1.
- **High-precision audit triage tier:** At 20%, Combined (`High` only) reaches **86.8% ± 1.9%** precision with just **2.5% ± 0.4%** clean FPR (vs. **72.8% ± 6.7%** precision / **7.4% ± 2.5%** FPR for rules-only), giving auditors a clean first-pass queue.
- **Stronger continuous ranking (PR-AUC):** `combined_risk_score` beats `rules_score` in Average Precision at **4/4** tested injection rates — reaching **0.845** vs. **0.831** (`anomaly_score`: **0.623**) at 20%, and **0.794** vs. **0.709** (`+0.085`) at 5%, confirming that weighted fusion improves continuous audit-queue ordering across thresholds.

### Where the Combined System Does NOT Help (Honest Trade-Offs & Flagged Behaviors)
- **False Positive Rate trade-off at Medium+:** Enforcing a Medium floor for any rule OR Isolation Forest flag roughly doubles clean FPR at 20% (**7.4% ± 2.5%** → **14.2% ± 2.6%**), so rules-only retains slightly higher overall F1 at 20%–30% injection (**74.7% ± 3.7%** vs. **70.6% ± 3.3%**).
- **No incremental gain on `bid_rotation`, `cover_bidding`, or `fixed_ring`:** Rules-only already achieves **100.0% ± 0.0%**, **100.0% ± 0.0%**, and **100.0% ± 0.0%** recall on those three patterns.
- **Isolation Forest anomaly masking at high injection rates (30%):** As collusion grows from 5% to 30%, Isolation Forest standalone recall drops from **88.5% ± 3.8%** to **45.6% ± 1.8%** — classic unsupervised masking when anomalies cease to be rare. Meanwhile `identical_pricing` remains the hardest pattern overall (**40.6% ± 8.7%** recall at 20%) because a single near-identical pair only perturbs 2 of 13 features.

### Defensible Case for Each Detection Layer
1. **Rule Screens (Module 2):** Strongest standalone F1 at moderate-to-high prevalence (20%–30%) and court-/audit-defensible explanations for well-specified schemes (`bid_rotation`, `cover_bidding`, `fixed_ring`).
2. **Unsupervised Isolation Forest (Module 3):** Essential at realistic low prevalence (5%–10%), where it outperforms rules-only on F1 and FPR, serves as a safety net for uncodified anomalies like `identical_pricing` (+33.5 percentage points recall over rules-only at 20%), and lifts continuous PR-AUC when fused with rules.
3. **Co-Bidding Network Graph (Module 4):** Not a full-dataset replacement (overall tender recall **45.3% ± 5.2%** at 20%), but delivers **100.0% ± 0.0%** `fixed_ring` recall and the highest precision at low prevalence (5%–10%), while providing the visual ring map for investigators.
