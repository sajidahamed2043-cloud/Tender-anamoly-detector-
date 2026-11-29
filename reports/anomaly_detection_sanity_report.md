# TenderGuard Module 3 — Anomaly Detection & Combined Risk Sanity Report

Evaluated on **650** tenders (**500** clean, **150** collusive).
Active IsolationForest backend: **`sklearn`**.
Empirical risk_level cutoffs: **Medium >= 43.90**, **High >= 59.66**.

| Detector | bid_rotation recall | cover_bidding recall | fixed_ring recall | identical_pricing recall | Overall recall | Clean FPR | Flagged |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Isolation Forest alone (is_anomaly) | 81.6% | 15.8% | 100.0% | 29.7% | 56.7% | 6.4% | 117 |
| Rules-only (Module 2 ANY_SCREEN) | 100.0% | 100.0% | 100.0% | 16.2% | 79.3% | 6.6% | 152 |
| Combined (rules OR is_anomaly) | 100.0% | 100.0% | 100.0% | 37.8% | 84.7% | 12.4% | 189 |
| Combined risk_level >= Medium | 100.0% | 100.0% | 100.0% | 37.8% | 84.7% | 12.4% | 189 |
| Combined risk_level == High | 100.0% | 68.4% | 54.1% | 13.5% | 59.3% | 1.8% | 98 |
