"""Unsupervised campaign recovery using ConfidenceScorer and global bridge tests."""

from __future__ import annotations

from collections import Counter

import networkx as nx

from . import config
from .confidence import ConfidenceScorer
from .graph_builder import WorldGraph, load_world


ATTRIBUTION_TYPES = frozenset({"upi", "phone", "kit_id", "tracking_id", "email"})


def _build_profile(
    campaign_id: str,
    member_ids: list[str],
    top_fps: list[dict[str, object]],
    first_seen: str,
    last_seen: str,
    world: WorldGraph,
) -> str:
    """Build a plain-language, evidence-based infrastructure profile."""
    type_counts = Counter(world.indicators_by_id[iid]["type"] for iid in member_ids)
    dom_cnt = type_counts.get("domain", 0)
    fp_by_type: dict[str, list[str]] = {}
    for fp in top_fps:
        fp_by_type.setdefault(str(fp["type"]), []).append(str(fp["value"]))

    trait_parts: list[str] = []
    if fp_by_type.get("upi"):
        trait_parts.append(f"shared UPI handle(s) {', '.join(fp_by_type['upi'][:2])}")
    if fp_by_type.get("kit_id"):
        trait_parts.append(f"phishing kit(s) {', '.join(fp_by_type['kit_id'][:2])}")
    if fp_by_type.get("tracking_id"):
        trait_parts.append(f"tracking ID(s) {', '.join(fp_by_type['tracking_id'][:2])}")
    if fp_by_type.get("phone"):
        trait_parts.append(f"phone number(s) {', '.join(fp_by_type['phone'][:2])}")
    if fp_by_type.get("cert_fingerprint"):
        trait_parts.append(f"{len(fp_by_type['cert_fingerprint'])} non-bridge TLS certificate(s)")

    traits = "; ".join(trait_parts) if trait_parts else "shared attribution fingerprints"
    return (
        f"Cluster {campaign_id} groups {dom_cnt} suspected domains ({len(member_ids)} total indicators) "
        f"active between {first_seen} and {last_seen}, linked by {traits}."
    )


def detect_campaigns(
    world_or_engine: object | None = None,
    scorer: ConfidenceScorer | None = None,
) -> dict[str, object]:
    """Detect infrastructure campaigns without domain keywords or ground-truth labels."""
    if world_or_engine is None:
        world = load_world()
        active_scorer = scorer or ConfidenceScorer(world)
    elif hasattr(world_or_engine, "world") and hasattr(world_or_engine, "scorer"):
        world = world_or_engine.world
        active_scorer = world_or_engine.scorer
    elif isinstance(world_or_engine, WorldGraph):
        world = world_or_engine
        active_scorer = scorer or ConfidenceScorer(world)
    else:
        raise TypeError("detect_campaigns expects a PivotEngine, WorldGraph, or None.")

    # 1. Build a graph over DOMAINS only, connected through non-bridge attribution
    #    fingerprints with strength >= CAMPAIGN_ATTR_MIN_STRENGTH (0.50).
    domain_ids = sorted(
        iid for iid, ind in world.indicators_by_id.items() if ind["type"] == "domain"
    )
    dom_graph = nx.Graph()
    dom_graph.add_nodes_from(domain_ids)

    clustering_fps: set[str] = set()
    for fp_id, stats in active_scorer.fp_stats.items():
        if (
            stats.fp_type in ATTRIBUTION_TYPES
            and not stats.is_bridge
            and stats.strength >= config.CAMPAIGN_ATTR_MIN_STRENGTH
        ):
            doms = sorted(world.fingerprint_domains.get(fp_id, set()))
            if len(doms) >= 2:
                clustering_fps.add(fp_id)
                anchor = doms[0]
                for other in doms[1:]:
                    dom_graph.add_edge(anchor, other)

    # 2. Cluster by connected components (components >= min size become candidate campaigns)
    raw_components = [
        sorted(c)
        for c in nx.connected_components(dom_graph)
        if len(c) >= config.CAMPAIGN_MIN_DOMAIN_CLUSTER_SIZE
    ]
    raw_components.sort(key=lambda c: (-len(c), c[0]))

    dom_to_cluster_idx: dict[str, int] = {}
    cluster_members: list[set[str]] = []
    for idx, comp in enumerate(raw_components):
        cluster_members.append(set(comp))
        for dom_id in comp:
            dom_to_cluster_idx[dom_id] = idx

    # 3. Attach non-domain indicators to the cluster holding most of their strongly
    #    linked domains; ties or weak/bridge-only links remain "unclustered".
    diagnostics: dict[str, str] = {}
    unclustered: set[str] = {
        dom_id for dom_id in domain_ids if dom_id not in dom_to_cluster_idx
    }
    for dom_id in unclustered:
        diagnostics[dom_id] = "unclustered: no non-bridge attribution link >= 0.50 to a cluster"

    for fp_id, stats in sorted(active_scorer.fp_stats.items()):
        if stats.is_bridge:
            unclustered.add(fp_id)
            diagnostics[fp_id] = "unclustered: flagged as bridge_fingerprint"
            continue

        connected_doms = sorted(world.fingerprint_domains.get(fp_id, set()))
        if not connected_doms:
            unclustered.add(fp_id)
            diagnostics[fp_id] = "unclustered: no connected domains"
            continue

        cluster_votes: Counter[int] = Counter()
        strong_dom_count = 0
        for dom_id in connected_doms:
            edge = active_scorer.domain_fp_scores.get((dom_id, fp_id))
            if edge is None or edge.strength < config.CAMPAIGN_ATTACH_MIN_STRENGTH:
                continue
            strong_dom_count += 1
            cidx = dom_to_cluster_idx.get(dom_id)
            if cidx is not None:
                cluster_votes[cidx] += 1

        if strong_dom_count == 0:
            unclustered.add(fp_id)
            diagnostics[fp_id] = (
                f"unclustered: weak signal ({stats.fp_type} strength {stats.strength:.3f} "
                f"< {config.CAMPAIGN_ATTACH_MIN_STRENGTH:.2f})"
            )
            continue

        if not cluster_votes:
            unclustered.add(fp_id)
            diagnostics[fp_id] = "unclustered: connected domains are unclustered"
            continue

        top_clusters = cluster_votes.most_common()
        best_cidx, best_votes = top_clusters[0]
        tied = len(top_clusters) > 1 and top_clusters[1][1] == best_votes
        if tied:
            unclustered.add(fp_id)
            diagnostics[fp_id] = (
                f"unclustered: tied across multiple clusters ({best_votes} domains each)"
            )
            continue

        # Must hold strict majority of strongly linked domains so shared benign pivots don't attach
        if best_votes * 2 <= strong_dom_count:
            unclustered.add(fp_id)
            diagnostics[fp_id] = (
                f"unclustered: only {best_votes}/{strong_dom_count} strongly linked domains in top cluster"
            )
            continue

        cluster_members[best_cidx].add(fp_id)
        diagnostics[fp_id] = f"attached: {best_votes}/{strong_dom_count} strongly linked domains"

    # 4. Assemble deterministic campaign objects ordered by total size descending
    ordered_indices = sorted(
        range(len(cluster_members)),
        key=lambda i: (-len(cluster_members[i]), min(cluster_members[i])),
    )

    campaigns: list[dict[str, object]] = []
    for out_idx, raw_idx in enumerate(ordered_indices, 1):
        cid = f"C{out_idx}"
        members = sorted(cluster_members[raw_idx])
        first_seen = min(world.indicators_by_id[m]["first_seen"] for m in members)
        last_seen = max(world.indicators_by_id[m]["last_seen"] for m in members)

        fps_in_cluster: list[dict[str, object]] = []
        for m in members:
            ind = world.indicators_by_id[m]
            if ind["type"] == "domain":
                continue
            st = active_scorer.fp_stats[m]
            fps_in_cluster.append(
                {
                    "id": m,
                    "type": st.fp_type,
                    "value": ind["value"],
                    "fanout": st.fanout,
                    "strength": round(st.strength, 4),
                }
            )
        fps_in_cluster.sort(key=lambda x: (-int(x["fanout"]), -float(x["strength"]), str(x["id"])))

        type_counts = Counter(world.indicators_by_id[m]["type"] for m in members)
        campaigns.append(
            {
                "campaign_id": cid,
                "size": len(members),
                "indicator_ids": members,
                "counts_by_type": dict(sorted(type_counts.items())),
                "top_shared_fingerprints": fps_in_cluster[:8],
                "first_seen": first_seen,
                "last_seen": last_seen,
                "profile": _build_profile(
                    cid, members, fps_in_cluster, first_seen, last_seen, world
                ),
            }
        )

    return {
        "campaigns": campaigns,
        "unclustered_ids": sorted(unclustered),
        "clustering_fingerprint_ids": sorted(clustering_fps),
        "diagnostics": diagnostics,
    }
