"""Command-line interface for TenderGuard Module 1 synthetic data generator."""

from __future__ import annotations

import argparse
import json
from typing import Sequence

from tenderguard.data_generator.config import COLLUSION_PATTERNS, DEFAULT_COLLUSION_MIX
from tenderguard.data_generator.generator import generate_dataset


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m tenderguard.data_generator",
        description=(
            "Generate a synthetic public procurement dataset with injected "
            "collusive bidding patterns for TenderGuard."
        ),
    )
    parser.add_argument(
        "--n-clean",
        type=int,
        default=500,
        help="Number of clean (non-collusive) tenders (default: 500).",
    )
    parser.add_argument(
        "--n-collusive",
        type=int,
        default=150,
        help="Number of collusive tenders (default: 150; ignored if --collusion-rate is set).",
    )
    parser.add_argument(
        "--collusion-rate",
        type=float,
        default=None,
        help=(
            "Optional fraction of collusive tenders in [0.0, 1.0), e.g. 0.10, 0.20, 0.30. "
            "Overrides --n-collusive."
        ),
    )
    parser.add_argument(
        "--mix",
        type=str,
        default=None,
        help=(
            "JSON dict of pattern weights for "
            f"{list(COLLUSION_PATTERNS)} (default: equal 25%% each)."
        ),
    )
    parser.add_argument(
        "--n-vendors",
        type=int,
        default=120,
        help="Total number of vendors to generate (default: 120).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for reproducibility (default: 42).",
    )
    parser.add_argument(
        "--out-dir",
        type=str,
        default="data/",
        help="Output directory for CSV files (default: data/).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    mix = dict(DEFAULT_COLLUSION_MIX)
    if args.mix is not None:
        mix = json.loads(args.mix)

    result = generate_dataset(
        n_clean=args.n_clean,
        n_collusive=args.n_collusive,
        collusion_rate=args.collusion_rate,
        collusion_rate_mix=mix,
        n_vendors=args.n_vendors,
        seed=args.seed,
        out_dir=args.out_dir,
    )

    n_total = len(result.tenders)
    n_coll = int(result.labels["is_collusive"].sum())
    pct = 100.0 * n_coll / n_total if n_total else 0.0

    print(f"Generated TenderGuard dataset in '{args.out_dir}' (seed={args.seed}):")
    print(f"  tenders.csv : {len(result.tenders):,} rows ({n_total - n_coll:,} clean, {n_coll:,} collusive = {pct:.1f}%)")
    print(f"  bids.csv    : {len(result.bids):,} rows")
    print(f"  vendors.csv : {len(result.vendors):,} rows")
    print(f"  labels.csv  : {len(result.labels):,} rows (separate ground-truth file)")
    print("  Collusion pattern breakdown:")
    breakdown = result.labels.loc[result.labels["is_collusive"], "pattern_type"].value_counts()
    for pattern in COLLUSION_PATTERNS:
        print(f"    - {pattern:18s}: {int(breakdown.get(pattern, 0)):,}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
