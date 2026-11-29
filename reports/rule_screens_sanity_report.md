# TenderGuard Module 2 — Rule Screens Sanity Report

Evaluated on **650** tenders (**500** clean, **150** collusive).

| Screen | bid_rotation recall | cover_bidding recall | fixed_ring recall | identical_pricing recall | Overall recall | Clean FPR | Flagged |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| repeated_bidder_pairs | 100.0% | 13.2% | 100.0% | 2.7% | 54.0% | 5.2% | 107 |
| rotating_winners | 100.0% | 0.0% | 0.0% | 0.0% | 25.3% | 0.0% | 38 |
| cover_bid_clustering | 0.0% | 100.0% | 8.1% | 5.4% | 28.7% | 0.2% | 44 |
| price_close_to_estimate | 26.3% | 26.3% | 5.4% | 8.1% | 16.7% | 1.6% | 33 |
| ANY_SCREEN (union) | 100.0% | 100.0% | 100.0% | 16.2% | 79.3% | 6.6% | 152 |
