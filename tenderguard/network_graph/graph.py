"""Co-bidding graph construction, community detection, vendor profiles, and JSON export."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations
import json
from pathlib import Path
from typing import Any

import networkx as nx
from networkx.algorithms.community import (
    greedy_modularity_communities,
    louvain_communities,
)
import numpy as np
import pandas as pd

CLUSTER_COLUMNS: tuple[str, ...] = (
    "cluster_id",
    "size",
    "internal_edges",
    "internal_density",
    "avg_edge_weight",
    "max_edge_weight",
    "external_weight_ratio",
    "is_suspicious",
    "members",
    "reason",
)

VENDOR_PROFILE_COLUMNS: tuple[str, ...] = (
    "vendor_id",
    "name",
    "cluster_id",
    "cluster_size",
    "in_suspicious_cluster",
    "total_bids",
    "total_wins",
    "overall_win_share",
    "cluster_bids",
    "cluster_wins",
    "cluster_win_share",
    "avg_win_price_gap_vs_estimate",
    "degree",
    "strength",
)


@dataclass(frozen=True)
class NetworkGraphConfig:
    """Data-driven parameters for co-bidding community detection and ring flagging."""

    community_method: str = "louvain"  # "louvain" or "greedy"
    resolution: float = 1.0
    seed: int = 42
    min_cluster_size: int = 3
    weight_percentile: float = 95.0
    weight_z_threshold: float = 2.0
    min_avg_edge_weight: float = 3.0
    min_internal_density: float = 0.50


def build_cobidding_graph(
    bids_df: pd.DataFrame,
    vendors_df: pd.DataFrame | None = None,
) -> nx.Graph:
    """Build an undirected weighted co-bidding graph from ``bids_df`` (and optional ``vendors_df``).

    Nodes represent ``vendor_id`` with attributes ``vendor_id``, ``name``,
    ``registration_class``, ``district``, and ``participation_count`` (populated
    from ``vendors_df`` when provided, otherwise derived from ``bids_df``).

    Edges connect any two vendors that bid on at least one shared tender, with:
    - ``weight``: number of shared tenders (co-occurrence count)
    - ``shared_tender_ids``: sorted list of shared ``tender_id`` strings
    - ``wins_by_vendor``: dict ``{u: wins_u, v: wins_v}`` counting how many
      shared tenders each vendor won while the other also bid
    - ``win_rotation_count``: number of winner alternations between ``u`` and
      ``v`` across their shared tenders (in tender_id order)
    """
    G = nx.Graph()

    # 1. Add nodes with vendor metadata
    bid_counts = bids_df.groupby("bidder_id").size().to_dict() if len(bids_df) else {}
    if vendors_df is not None and len(vendors_df) > 0:
        for row in vendors_df.itertuples(index=False):
            vid = str(row.vendor_id)
            G.add_node(
                vid,
                vendor_id=vid,
                name=str(getattr(row, "name", vid)),
                registration_class=str(getattr(row, "registration_class", "")),
                district=str(getattr(row, "district", "")),
                participation_count=int(
                    getattr(row, "participation_count", bid_counts.get(vid, 0))
                ),
            )

    # Ensure every bidder appearing in bids_df exists as a node even if vendors_df is omitted
    if len(bids_df) > 0:
        for vid_raw in sorted(bids_df["bidder_id"].astype(str).unique()):
            if vid_raw not in G:
                G.add_node(
                    vid_raw,
                    vendor_id=vid_raw,
                    name=vid_raw,
                    registration_class="",
                    district="",
                    participation_count=int(bid_counts.get(vid_raw, 0)),
                )

    # 2. Accumulate pairwise shared tenders and pair-level win sequences
    pair_tenders: dict[tuple[str, str], list[str]] = defaultdict(list)
    pair_winner_seq: dict[tuple[str, str], list[str]] = defaultdict(list)
    pair_wins: dict[tuple[str, str], dict[str, int]] = {}

    if len(bids_df) > 0:
        for tid, group in bids_df.groupby("tender_id", sort=True):
            tid_str = str(tid)
            bidders = sorted(set(group["bidder_id"].astype(str).tolist()))
            winners = group.loc[group["is_winner"].astype(bool), "bidder_id"].astype(str)
            winner_id = str(winners.iloc[0]) if len(winners) > 0 else None

            for u, v in combinations(bidders, 2):
                pair = (u, v)
                pair_tenders[pair].append(tid_str)
                if pair not in pair_wins:
                    pair_wins[pair] = {u: 0, v: 0}
                if winner_id == u or winner_id == v:
                    pair_wins[pair][winner_id] += 1
                    pair_winner_seq[pair].append(winner_id)

    for (u, v), tids in pair_tenders.items():
        seq = pair_winner_seq.get((u, v), [])
        alternations = sum(1 for i in range(1, len(seq)) if seq[i] != seq[i - 1])
        G.add_edge(
            u,
            v,
            weight=int(len(tids)),
            shared_tender_ids=sorted(tids),
            wins_by_vendor=dict(pair_wins[(u, v)]),
            win_rotation_count=int(alternations),
        )

    return G


def detect_clusters(
    G: nx.Graph,
    *,
    config: NetworkGraphConfig | dict[str, Any] | None = None,
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Partition ``G`` into vendor communities and flag suspicious ring clusters.

    Uses weighted Louvain (default) or greedy modularity communities from
    NetworkX, computes per-cluster density and co-occurrence strength, and flags
    clusters exceeding data-driven weight & density cutoffs. Also annotates
    each node in ``G`` with ``cluster_id`` and ``is_suspicious`` attributes.

    Returns ``(clusters_df, node_to_cluster)``.
    """
    if config is None:
        cfg = NetworkGraphConfig()
    elif isinstance(config, NetworkGraphConfig):
        cfg = config
    elif isinstance(config, dict):
        cfg = NetworkGraphConfig(**config)
    else:
        raise TypeError(
            f"Expected NetworkGraphConfig, dict, or None; got {type(config).__name__}"
        )

    if G.number_of_nodes() == 0:
        return pd.DataFrame(columns=list(CLUSTER_COLUMNS)), {}

    if G.number_of_edges() == 0:
        raw_communities = [{n} for n in sorted(G.nodes())]
    elif cfg.community_method == "louvain":
        raw_communities = list(
            louvain_communities(
                G, weight="weight", resolution=cfg.resolution, seed=cfg.seed
            )
        )
    elif cfg.community_method == "greedy":
        raw_communities = list(
            greedy_modularity_communities(
                G, weight="weight", resolution=cfg.resolution
            )
        )
    else:
        raise ValueError(
            f"community_method must be 'louvain' or 'greedy'; got {cfg.community_method!r}"
        )

    # Data-driven edge-weight cutoff from the graph's empirical edge weight distribution
    all_weights = np.array(
        [float(d.get("weight", 1.0)) for _, _, d in G.edges(data=True)], dtype=float
    )
    if len(all_weights) > 0:
        pct_cutoff = float(np.percentile(all_weights, cfg.weight_percentile))
        z_cutoff = float(
            np.mean(all_weights) + cfg.weight_z_threshold * np.std(all_weights)
        )
        weight_cutoff = max(float(cfg.min_avg_edge_weight), pct_cutoff, z_cutoff)
    else:
        weight_cutoff = float(cfg.min_avg_edge_weight)

    overall_density = float(nx.density(G))
    density_cutoff = max(float(cfg.min_internal_density), min(0.85, overall_density))

    # Compute raw metrics per community, then assign deterministic cluster_id ordering
    unsorted_rows: list[dict[str, Any]] = []
    for comm in raw_communities:
        members = sorted(str(n) for n in comm)
        size = len(members)
        sub = G.subgraph(members)
        internal_edges = sub.number_of_edges()
        internal_density = float(nx.density(sub)) if size > 1 else 0.0

        int_weights = [float(d.get("weight", 1.0)) for _, _, d in sub.edges(data=True)]
        avg_weight = float(np.mean(int_weights)) if int_weights else 0.0
        max_weight = float(np.max(int_weights)) if int_weights else 0.0
        total_int_weight = float(np.sum(int_weights))

        # External weight going from cluster members to non-members
        member_set = set(members)
        ext_weight = 0.0
        for u in members:
            for v, edata in G[u].items():
                if v not in member_set:
                    ext_weight += float(edata.get("weight", 1.0))
        denom = total_int_weight + ext_weight
        ext_ratio = float(ext_weight / denom) if denom > 0 else 0.0

        is_suspicious = (
            size >= cfg.min_cluster_size
            and avg_weight >= weight_cutoff
            and internal_density >= density_cutoff
        )
        if is_suspicious:
            reason = (
                f"Compact cluster of {size} vendors with internal density "
                f"{internal_density:.2f} (>= {density_cutoff:.2f}) and avg shared "
                f"tenders {avg_weight:.1f} (>= data-driven cutoff {weight_cutoff:.1f}); "
                f"external weight ratio={ext_ratio:.1%}."
            )
        else:
            reason = ""

        unsorted_rows.append(
            {
                "size": size,
                "internal_edges": internal_edges,
                "internal_density": round(internal_density, 4),
                "avg_edge_weight": round(avg_weight, 4),
                "max_edge_weight": round(max_weight, 4),
                "external_weight_ratio": round(ext_ratio, 4),
                "is_suspicious": bool(is_suspicious),
                "members": members,
                "reason": reason,
            }
        )

    # Sort deterministically: suspicious first, then highest avg_edge_weight, then first member ID
    unsorted_rows.sort(
        key=lambda r: (
            not r["is_suspicious"],
            -r["avg_edge_weight"],
            -r["internal_density"],
            r["members"][0],
        )
    )

    node_to_cluster: dict[str, int] = {}
    rows: list[dict[str, Any]] = []
    for cid, row in enumerate(unsorted_rows):
        row["cluster_id"] = cid
        rows.append(row)
        for member in row["members"]:
            node_to_cluster[member] = cid
            G.nodes[member]["cluster_id"] = cid
            G.nodes[member]["is_suspicious"] = bool(row["is_suspicious"])

    # Annotate edges with whether they lie inside a suspicious cluster
    for u, v, edata in G.edges(data=True):
        same_cluster = node_to_cluster.get(u) == node_to_cluster.get(v)
        both_susp = bool(G.nodes[u].get("is_suspicious", False)) and bool(
            G.nodes[v].get("is_suspicious", False)
        )
        edata["is_suspicious_edge"] = bool(same_cluster and both_susp)

    clusters_df = pd.DataFrame(rows, columns=list(CLUSTER_COLUMNS))
    clusters_df.attrs["weight_cutoff"] = round(weight_cutoff, 4)
    clusters_df.attrs["density_cutoff"] = round(density_cutoff, 4)
    return clusters_df, node_to_cluster


def vendor_risk_profile(
    vendor_id: str,
    G: nx.Graph,
    clusters_df: pd.DataFrame,
    tenders_df: pd.DataFrame,
    bids_df: pd.DataFrame,
) -> dict[str, Any]:
    """Build a per-vendor network & bidding risk profile dictionary."""
    vid = str(vendor_id)
    if vid not in G:
        raise KeyError(f"Vendor {vid!r} not found in co-bidding graph.")

    node_attrs = G.nodes[vid]
    cid = int(node_attrs.get("cluster_id", -1))
    cluster_row = (
        clusters_df.loc[clusters_df["cluster_id"] == cid].iloc[0]
        if cid >= 0 and len(clusters_df) > 0
        else None
    )
    cluster_members = (
        set(cluster_row["members"]) if cluster_row is not None else {vid}
    )
    cluster_size = int(cluster_row["size"]) if cluster_row is not None else 1
    in_suspicious = (
        bool(cluster_row["is_suspicious"]) if cluster_row is not None else False
    )

    v_bids = bids_df.loc[bids_df["bidder_id"].astype(str) == vid].copy()
    total_bids = int(len(v_bids))
    v_wins = v_bids.loc[v_bids["is_winner"].astype(bool)]
    total_wins = int(len(v_wins))
    overall_win_share = float(total_wins / total_bids) if total_bids > 0 else 0.0

    # Bids & wins in tenders where at least one other member of the same cluster also bid
    other_members = cluster_members - {vid}
    if total_bids > 0 and other_members:
        v_tids = set(v_bids["tender_id"].astype(str))
        co_tids = set(
            bids_df.loc[
                bids_df["tender_id"].astype(str).isin(v_tids)
                & bids_df["bidder_id"].astype(str).isin(other_members),
                "tender_id",
            ].astype(str)
        )
        c_bids_df = v_bids.loc[v_bids["tender_id"].astype(str).isin(co_tids)]
        cluster_bids = int(len(c_bids_df))
        cluster_wins = int(c_bids_df["is_winner"].astype(bool).sum())
        cluster_win_share = (
            float(cluster_wins / cluster_bids) if cluster_bids > 0 else 0.0
        )
    else:
        cluster_bids = 0
        cluster_wins = 0
        cluster_win_share = 0.0

    # Average (quoted_price - estimated_cost) / estimated_cost on this vendor's wins
    if total_wins > 0:
        est_map = dict(
            zip(
                tenders_df["tender_id"].astype(str),
                tenders_df["estimated_cost"].astype(float),
            )
        )
        gaps: list[float] = []
        for row in v_wins.itertuples(index=False):
            est = est_map.get(str(row.tender_id), 0.0)
            if est > 0:
                gaps.append((float(row.quoted_price) - est) / est)
        avg_win_gap = float(np.mean(gaps)) if gaps else 0.0
    else:
        avg_win_gap = 0.0

    degree = int(G.degree(vid))
    strength = float(G.degree(vid, weight="weight"))

    return {
        "vendor_id": vid,
        "name": str(node_attrs.get("name", vid)),
        "cluster_id": cid,
        "cluster_size": cluster_size,
        "in_suspicious_cluster": in_suspicious,
        "total_bids": total_bids,
        "total_wins": total_wins,
        "overall_win_share": round(overall_win_share, 4),
        "cluster_bids": cluster_bids,
        "cluster_wins": cluster_wins,
        "cluster_win_share": round(cluster_win_share, 4),
        "avg_win_price_gap_vs_estimate": round(avg_win_gap, 4),
        "degree": degree,
        "strength": round(strength, 2),
    }


def build_all_vendor_profiles(
    G: nx.Graph,
    clusters_df: pd.DataFrame,
    tenders_df: pd.DataFrame,
    bids_df: pd.DataFrame,
) -> pd.DataFrame:
    """Compute ``vendor_risk_profile`` for every vendor in ``G`` as a DataFrame."""
    rows = [
        vendor_risk_profile(vid, G, clusters_df, tenders_df, bids_df)
        for vid in sorted(G.nodes())
    ]
    return pd.DataFrame(rows, columns=list(VENDOR_PROFILE_COLUMNS))


def export_graph_json(
    G: nx.Graph,
    clusters_df: pd.DataFrame | None = None,
    out_path: str | Path | None = None,
) -> dict[str, Any]:
    """Export the annotated co-bidding graph as NetworkX node-link JSON.

    Uses ``nx.node_link_data(G, edges='links')`` so the exported JSON can be
    consumed directly by vis-network / Cytoscape and round-trips cleanly via
    ``load_graph_json()``.
    """
    export_G = G.copy()
    if clusters_df is not None and len(clusters_df) > 0:
        export_G.graph["clusters"] = clusters_df.to_dict(orient="records")
        export_G.graph["weight_cutoff"] = clusters_df.attrs.get("weight_cutoff")
        export_G.graph["density_cutoff"] = clusters_df.attrs.get("density_cutoff")

    data = nx.node_link_data(export_G, edges="links")
    if out_path is not None:
        path = Path(out_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data


def load_graph_json(path_or_data: str | Path | dict[str, Any]) -> nx.Graph:
    """Reload a co-bidding graph exported by ``export_graph_json``."""
    if isinstance(path_or_data, dict):
        data = path_or_data
    else:
        data = json.loads(Path(path_or_data).read_text(encoding="utf-8"))
    return nx.node_link_graph(data, edges="links")
