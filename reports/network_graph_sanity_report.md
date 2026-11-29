# TenderGuard Module 4 — Co-Bidding Network Graph Sanity Report

Evaluated on **650** tenders (**500** clean, **150** collusive).
Detected **8** total communities, **4** flagged as suspicious (data-driven cutoffs: avg edge weight >= **4.5519**, internal density >= **0.621**).

| Evaluation Level | bid_rotation recall | cover_bidding recall | fixed_ring recall | identical_pricing recall | Overall recall | Clean FPR | Flagged |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Tender-level (>=2 bidders in same suspicious cluster) | 28.9% | 5.3% | 100.0% | 2.7% | 34.0% | 2.2% | 62 |
| Vendor-level (vendor inside a suspicious cluster) | 40.0% | 5.4% | 100.0% | 3.2% | 71.4% | 1.0% | 16 |

## Flagged Suspicious Clusters

| Cluster ID | Size | Internal Density | Avg Edge Weight | Ext. Weight Ratio | Members |
| ---: | ---: | ---: | ---: | ---: | --- |
| 0 | 5 | 1.00 | 13.0 | 13.3% | `VND-0002, VND-0009, VND-0024, VND-0044, VND-0054` |
| 1 | 3 | 1.00 | 13.0 | 0.0% | `VND-0049, VND-0076, VND-0108` |
| 2 | 3 | 1.00 | 11.0 | 0.0% | `VND-0003, VND-0055, VND-0056` |
| 3 | 5 | 1.00 | 8.4 | 89.8% | `VND-0028, VND-0029, VND-0051, VND-0065, VND-0072` |
