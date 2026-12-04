"""Max-product pivot traversal and result assembly for ScamScope."""

from __future__ import annotations

import heapq
import time
from pathlib import Path

from . import config
from .confidence import ConfidenceScorer, confidence_band, display_confidence
from .graph_builder import WorldGraph, load_world


class PivotEngine:
    """Graph pivot engine operating solely on world/ indicators, relationships, and evidence."""

    def __init__(self, world_dir: Path | str | None = None) -> None:
        self.world: WorldGraph = load_world(world_dir)
        self.scorer: ConfidenceScorer = ConfidenceScorer(self.world)

    def pivot(
        self,
        seed: str,
        depth: int | None = None,
        min_conf: float | None = None,
    ) -> dict[str, object]:
        """Traverse up to `depth` hops from `seed` returning indicators >= `min_conf`."""
        t0 = time.perf_counter()

        max_depth = config.DEFAULT_DEPTH if depth is None else int(depth)
        threshold = config.DEFAULT_MIN_CONF if min_conf is None else float(min_conf)
        if max_depth < 0:
            raise ValueError("depth must be >= 0")
        if not (0.0 <= threshold <= 1.0):
            raise ValueError("min_conf must be between 0.0 and 1.0")

        seed_ind = self.world.resolve_seed(seed)
        seed_id = seed_ind["id"]
        seed_type = seed_ind["type"]

        # Track best confidence per domain and per hop so depth-limited max-product is exact
        best_domain_conf: dict[str, float] = {}
        best_domain_info: dict[str, tuple[int, tuple[str, ...]]] = {}
        seen_domain_states: dict[str, list[tuple[int, float]]] = {}

        # Winning domain-to-domain edges and seed-to-domain edges
        traversed_corrob_edges: set[tuple[str, str]] = set()
        seed_fp_domain_edges: list[tuple[str, str]] = []
        suppressed_seen: dict[tuple[str, str, str], dict[str, str]] = {}

        def record_suppressed(src: str, tgt: str, rel_type: str, reason: str) -> None:
            key = (src, tgt, rel_type)
            if key not in suppressed_seen:
                suppressed_seen[key] = {
                    "source": src,
                    "target": tgt,
                    "relationship": rel_type,
                    "reason": reason,
                }

        pq: list[tuple[float, int, str, tuple[str, ...]]] = []

        if seed_type == "domain":
            best_domain_conf[seed_id] = 1.0
            best_domain_info[seed_id] = (0, (seed_id,))
            heapq.heappush(pq, (-1.0, 0, seed_id, (seed_id,)))
        else:
            # Fingerprint seed: first expand to directly connected domains (hop 1)
            dom_rels = self.world.fingerprint_rels.get(seed_id, {})
            if max_depth >= 1:
                for dom_id in sorted(dom_rels.keys()):
                    edge = self.scorer.domain_fp_scores[(dom_id, seed_id)]
                    if edge.suppressed:
                        record_suppressed(seed_id, dom_id, edge.rel_type, edge.reason)
                        continue
                    if edge.strength >= threshold:
                        seed_fp_domain_edges.append((dom_id, seed_id))
                        best_domain_conf[dom_id] = edge.strength
                        best_domain_info[dom_id] = (1, (seed_id, dom_id))
                        heapq.heappush(pq, (-edge.strength, 1, dom_id, (seed_id, dom_id)))

        while pq:
            neg_conf, hop, dom_id, path = heapq.heappop(pq)
            conf = -neg_conf

            # Check if dominated by an already-expanded state at <= hop with >= conf
            prior_states = seen_domain_states.get(dom_id, [])
            if any(p_hop <= hop and p_conf >= conf - 1e-12 for p_hop, p_conf in prior_states):
                continue
            seen_domain_states.setdefault(dom_id, []).append((hop, conf))

            if conf > best_domain_conf.get(dom_id, -1.0):
                best_domain_conf[dom_id] = conf
                best_domain_info[dom_id] = (hop, path)

            # Collect suppressed direct domain-domain edges incident to this reached domain
            for (d1, d2, rel_type), edge in self.scorer.direct_domain_scores.items():
                if d1 == dom_id or d2 == dom_id:
                    other = d2 if d1 == dom_id else d1
                    if edge.suppressed:
                        record_suppressed(dom_id, other, rel_type, edge.reason)

            if hop >= max_depth:
                continue

            for nbr_id, corrob in self.scorer.corroborated_adj.get(dom_id, {}).items():
                if nbr_id in path:
                    continue
                if corrob.confidence < config.MIN_EDGE_STRENGTH:
                    record_suppressed(dom_id, nbr_id, corrob.primary_rel_type, corrob.reason)
                    continue
                next_conf = conf * corrob.confidence
                if next_conf < threshold:
                    continue
                next_hop = hop + 1
                nbr_prior = seen_domain_states.get(nbr_id, [])
                if any(p_hop <= next_hop and p_conf >= next_conf - 1e-12 for p_hop, p_conf in nbr_prior):
                    continue
                traversed_corrob_edges.add((dom_id, nbr_id) if dom_id < nbr_id else (nbr_id, dom_id))
                if next_conf > best_domain_conf.get(nbr_id, -1.0):
                    best_domain_conf[nbr_id] = next_conf
                    best_domain_info[nbr_id] = (next_hop, path + (corrob.primary_fp_id, nbr_id))
                heapq.heappush(
                    pq,
                    (-next_conf, next_hop, nbr_id, path + (corrob.primary_fp_id, nbr_id)),
                )

        # Attach strong fingerprints for all reached domains (within depth and min_conf)
        discovered: dict[str, dict[str, object]] = {}
        raw_discovered_conf: dict[str, float] = {}
        domain_fp_links_to_emit: set[tuple[str, str]] = set(seed_fp_domain_edges)

        for dom_id, dom_conf in best_domain_conf.items():
            dom_hop, dom_path = best_domain_info[dom_id]
            if dom_id != seed_id and dom_conf >= threshold:
                ind = self.world.indicators_by_id[dom_id]
                disp_conf = display_confidence(dom_conf)
                raw_discovered_conf[dom_id] = dom_conf
                discovered[dom_id] = {
                    "id": dom_id,
                    "type": ind["type"],
                    "value": ind["value"],
                    "hop": dom_hop,
                    "path_confidence": disp_conf,
                    "display_confidence": disp_conf,
                    "confidence_band": confidence_band(dom_conf),
                    "path": list(dom_path),
                }

            for fp_id in self.world.domain_fingerprints.get(dom_id, {}):
                edge = self.scorer.domain_fp_scores[(dom_id, fp_id)]
                if edge.suppressed:
                    record_suppressed(dom_id, fp_id, edge.rel_type, edge.reason)
                    continue
                if dom_hop + 1 > max_depth:
                    continue
                fp_conf = dom_conf * edge.strength
                if fp_conf < threshold:
                    continue
                domain_fp_links_to_emit.add((dom_id, fp_id))
                if fp_id == seed_id:
                    continue
                prev_raw = raw_discovered_conf.get(fp_id)
                if prev_raw is None or fp_conf > prev_raw:
                    fp_ind = self.world.indicators_by_id[fp_id]
                    disp_fp = display_confidence(fp_conf)
                    raw_discovered_conf[fp_id] = fp_conf
                    discovered[fp_id] = {
                        "id": fp_id,
                        "type": fp_ind["type"],
                        "value": fp_ind["value"],
                        "hop": dom_hop + 1,
                        "path_confidence": disp_fp,
                        "display_confidence": disp_fp,
                        "confidence_band": confidence_band(fp_conf),
                        "path": list(dom_path) + [fp_id],
                    }

        # Assemble links list with real evidence IDs
        links: list[dict[str, object]] = []
        returned_ids = set(discovered.keys()) | {seed_id}

        for d1, d2 in sorted(traversed_corrob_edges):
            if d1 in returned_ids and d2 in returned_ids:
                corrob = self.scorer.corroborated_adj[d1][d2]
                disp_link = display_confidence(corrob.confidence)
                links.append(
                    {
                        "source": d1,
                        "target": d2,
                        "relationship": corrob.primary_rel_type,
                        "evidence_ids": list(corrob.evidence_ids),
                        "confidence": disp_link,
                        "display_confidence": disp_link,
                        "confidence_band": confidence_band(corrob.confidence),
                        "reason": corrob.reason,
                        "flags": list(corrob.flags),
                        "contributing_signals": [dict(s) for s in corrob.contributing_signals],
                        "ignored_signals": [dict(s) for s in corrob.ignored_signals],
                    }
                )

        for dom_id, fp_id in sorted(domain_fp_links_to_emit):
            if dom_id in returned_ids and fp_id in returned_ids:
                edge = self.scorer.domain_fp_scores[(dom_id, fp_id)]
                fp_stats = self.scorer.fp_stats[fp_id]
                fp_ind = self.world.indicators_by_id[fp_id]
                disp_edge = display_confidence(edge.strength)
                links.append(
                    {
                        "source": dom_id,
                        "target": fp_id,
                        "relationship": edge.rel_type,
                        "evidence_ids": list(edge.evidence_ids),
                        "confidence": disp_edge,
                        "display_confidence": disp_edge,
                        "confidence_band": confidence_band(edge.strength),
                        "reason": edge.reason,
                        "flags": list(edge.flags),
                        "contributing_signals": [
                            {
                                "id": fp_id,
                                "type": fp_stats.fp_type,
                                "value": fp_ind["value"],
                                "fanout": fp_stats.fanout,
                            }
                        ],
                        "ignored_signals": [],
                    }
                )

        indicators_out = sorted(
            discovered.values(),
            key=lambda item: (-raw_discovered_conf[str(item["id"])], int(item["hop"]), str(item["id"])),
        )
        suppressed_out = sorted(
            suppressed_seen.values(),
            key=lambda item: (item["source"], item["target"], item["relationship"]),
        )
        runtime_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        return {
            "seed": {
                "id": seed_ind["id"],
                "type": seed_ind["type"],
                "value": seed_ind["value"],
            },
            "params": {
                "depth": max_depth,
                "min_conf": threshold,
            },
            "runtime_ms": runtime_ms,
            "indicators": indicators_out,
            "links": links,
            "suppressed_links": suppressed_out,
        }
