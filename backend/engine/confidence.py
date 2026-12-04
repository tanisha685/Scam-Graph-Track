"""Cached confidence scoring, fanout decay, bridge test, and corroboration logic."""

from __future__ import annotations

import math
from dataclasses import dataclass

import networkx as nx

from . import config
from .graph_builder import WorldGraph


_FP_LINK_PHRASE: dict[str, str] = {
    "collects_payment_to": "collect payments to the same UPI ID",
    "displays_phone": "display the same phone number",
    "uses_kit": "load the same phishing kit",
    "uses_tracking_id": "embed the same tracking ID",
    "uses_cert": "present the same TLS certificate",
    "registered_with_email": "are registered with the same email",
    "resolves_to": "resolve to the same IP address",
}

_DIRECT_EDGE_PHRASE: dict[str, str] = {
    "collects_payment_to": "collects payments to",
    "displays_phone": "displays phone number",
    "uses_kit": "loads phishing kit",
    "uses_tracking_id": "embeds tracking ID",
    "uses_cert": "presents TLS certificate",
    "registered_with_email": "is registered with email",
    "resolves_to": "resolves to IP",
    "hosted_on_same_asn": "shares ASN with",
    "same_registrar": "shares registrar with",
    "similar_name": "has a lexically similar name to",
}


@dataclass(frozen=True)
class FingerprintStats:
    """Cached fanout and bridge-test assessment for a fingerprint node."""

    fp_id: str
    fp_type: str
    fanout: int
    base_strength: float
    strength: float
    is_bridge: bool
    bridge_component_sizes: tuple[int, ...]
    isolated_domains: frozenset[str]
    bridge_domain_components: dict[str, int]
    flags: tuple[str, ...]


@dataclass(frozen=True)
class EdgeScore:
    """Scored direct relationship between a domain and a fingerprint (or domain-domain)."""

    source: str
    target: str
    rel_type: str
    evidence_ids: tuple[str, ...]
    strength: float
    flags: tuple[str, ...]
    reason: str
    suppressed: bool


@dataclass(frozen=True)
class CorroboratedDomainLink:
    """Corroborated domain-to-domain link formed by independent shared fingerprints."""

    domain_a: str
    domain_b: str
    confidence: float
    primary_rel_type: str
    primary_fp_id: str
    shared_fp_ids: tuple[str, ...]
    contributing_signals: tuple[dict[str, object], ...]
    ignored_signals: tuple[dict[str, object], ...]
    evidence_ids: tuple[str, ...]
    flags: tuple[str, ...]
    reason: str


def confidence_band(score: float) -> str:
    """Return qualitative confidence band for a confidence score."""
    if score >= 0.75:
        return "High"
    if score >= 0.50:
        return "Medium"
    return "Low"


def display_confidence(score: float) -> float:
    """Cap displayed confidence at 0.95 while keeping raw scores internal."""
    return round(min(score, 0.95), 6)


def _signal_label(score: float) -> str:
    return f"Confidence: {confidence_band(score)}."


class ConfidenceScorer:
    """Computes and caches fanout, bridge tests, edge strengths, and domain corroboration."""

    def __init__(self, world: WorldGraph) -> None:
        self.world = world
        self.fp_stats: dict[str, FingerprintStats] = {}
        self.domain_fp_scores: dict[tuple[str, str], EdgeScore] = {}
        self.direct_domain_scores: dict[tuple[str, str, str], EdgeScore] = {}
        self.corroborated_adj: dict[str, dict[str, CorroboratedDomainLink]] = {}
        self.suppressed_domain_pairs: dict[str, list[dict[str, str]]] = {}

        self._compute_all()

    def _compute_all(self) -> None:
        self._compute_fingerprint_stats()
        self._compute_direct_edge_scores()
        self._compute_corroborated_links()

    def _primary_rel_for_fp(self, fp_id: str, fp_type: str) -> str:
        rels_by_dom = self.world.fingerprint_rels.get(fp_id, {})
        for rel_list in rels_by_dom.values():
            if rel_list:
                return str(rel_list[0]["type"])
        return config.INDICATOR_PRIMARY_REL[fp_type]

    def _compute_fingerprint_stats(self) -> None:
        """Compute fanout decay and global-connectivity fixpoint bridge test at load time."""
        attribution_types = {"upi", "phone", "kit_id", "tracking_id", "email"}
        all_domain_ids = sorted(
            iid for iid, ind in self.world.indicators_by_id.items() if ind["type"] == "domain"
        )
        attr_fp_groups: dict[str, tuple[str, ...]] = {
            fp_id: tuple(sorted(doms))
            for fp_id, doms in self.world.fingerprint_domains.items()
            if self.world.indicators_by_id[fp_id]["type"] in attribution_types and len(doms) >= 2
        }
        candidates = [
            fp_id
            for fp_id, doms in sorted(self.world.fingerprint_domains.items())
            if len(doms) >= config.BRIDGE_MIN_FANOUT
        ]

        # Fixpoint iteration: start with no bridges, flag bridges under global attribution
        # connectivity excluding already-flagged bridges, and repeat until convergence.
        flagged_bridges: set[str] = set()
        bridge_group_sizes: dict[str, tuple[int, ...]] = {}
        last_eval: dict[str, tuple[tuple[int, ...], frozenset[str]]] = {}

        while True:
            newly_flagged: dict[str, tuple[int, ...]] = {}
            for fp_id in candidates:
                if fp_id in flagged_bridges:
                    continue

                g = nx.Graph()
                g.add_nodes_from(all_domain_ids)
                for other_fp, dom_tuple in attr_fp_groups.items():
                    if other_fp == fp_id or other_fp in flagged_bridges:
                        continue
                    anchor = dom_tuple[0]
                    for member in dom_tuple[1:]:
                        g.add_edge(anchor, member)

                comps = list(nx.connected_components(g))
                node_to_cidx: dict[str, int] = {}
                for idx, comp in enumerate(comps):
                    for d_id in comp:
                        node_to_cidx[d_id] = idx

                buckets: dict[int, list[str]] = {}
                for d_id in self.world.fingerprint_domains[fp_id]:
                    buckets.setdefault(node_to_cidx[d_id], []).append(d_id)

                all_touched_sizes = tuple(
                    sorted((len(comps[cidx]) for cidx in buckets), reverse=True)
                )
                substantial_sizes = tuple(
                    sorted(
                        (
                            len(comps[cidx])
                            for cidx in buckets
                            if len(comps[cidx]) >= config.BRIDGE_SUBSTANTIAL_COMPONENT_SIZE
                        ),
                        reverse=True,
                    )
                )
                singleton_doms = frozenset(
                    doms[0] for doms in buckets.values() if len(doms) == 1
                )
                last_eval[fp_id] = (all_touched_sizes, singleton_doms)

                if len(substantial_sizes) >= 2:
                    newly_flagged[fp_id] = substantial_sizes

            if not newly_flagged:
                break
            flagged_bridges.update(newly_flagged.keys())
            bridge_group_sizes.update(newly_flagged)

        # Record final global attribution component IDs per domain for each flagged bridge
        final_bridge_dom_comps: dict[str, dict[str, int]] = {}
        for fp_id in flagged_bridges:
            g = nx.Graph()
            g.add_nodes_from(all_domain_ids)
            for other_fp, dom_tuple in attr_fp_groups.items():
                if other_fp == fp_id or other_fp in flagged_bridges:
                    continue
                anchor = dom_tuple[0]
                for member in dom_tuple[1:]:
                    g.add_edge(anchor, member)
            node_to_cidx: dict[str, int] = {}
            for idx, comp in enumerate(nx.connected_components(g)):
                for d_id in comp:
                    node_to_cidx[d_id] = idx
            final_bridge_dom_comps[fp_id] = {
                d_id: node_to_cidx[d_id] for d_id in self.world.fingerprint_domains[fp_id]
            }

        for ind_id, ind in self.world.indicators_by_id.items():
            ind_type = ind["type"]
            if ind_type == "domain":
                continue

            domains = self.world.fingerprint_domains.get(ind_id, set())
            fanout = len(domains)
            rel_type = self._primary_rel_for_fp(ind_id, ind_type)
            prior = config.TYPE_PRIORS[rel_type]
            lam = config.FANOUT_LAMBDAS.get(ind_type, 0.01)
            base_strength = prior * math.exp(-lam * max(0, fanout - 1))

            is_bridge = ind_id in flagged_bridges
            comp_sizes, isolated = last_eval.get(ind_id, ((), frozenset()))
            flags: list[str] = []
            strength = base_strength

            if is_bridge:
                strength = base_strength * config.BRIDGE_PENALTY_MULTIPLIER
                sizes = bridge_group_sizes[ind_id]
                if len(sizes) == 2:
                    groups_desc = f"{sizes[0]} and {sizes[1]}"
                else:
                    groups_desc = ", ".join(str(s) for s in sizes[:-1]) + f", and {sizes[-1]}"
                fp_val = ind["value"]
                if strength < config.MIN_EDGE_STRENGTH:
                    flags.append(
                        f"bridge_fingerprint: {ind_type} {fp_val} (shared by {fanout} domains) "
                        f"is the only link between unconnected groups ({groups_desc} domains); ignored as evidence"
                    )
                else:
                    flags.append(
                        f"bridge_fingerprint: {ind_type} {fp_val} (shared by {fanout} domains) "
                        f"is the only link between unconnected groups ({groups_desc} domains); confidence penalised"
                    )

            self.fp_stats[ind_id] = FingerprintStats(
                fp_id=ind_id,
                fp_type=ind_type,
                fanout=fanout,
                base_strength=base_strength,
                strength=strength,
                is_bridge=is_bridge,
                bridge_component_sizes=comp_sizes,
                isolated_domains=isolated,
                bridge_domain_components=final_bridge_dom_comps.get(ind_id, {}),
                flags=tuple(flags),
            )

    def _compute_direct_edge_scores(self) -> None:
        """Score every domain-to-fingerprint edge and direct domain-to-domain edge."""
        for dom_id, fps in self.world.domain_fingerprints.items():
            for fp_id, rels in fps.items():
                stats = self.fp_stats[fp_id]
                rel_type = str(rels[0]["type"])
                ev_ids: list[str] = []
                for r in rels:
                    ev_ids.extend(r["evidence_ids"])  # type: ignore[arg-type]

                flags = list(stats.flags)
                edge_strength = stats.strength
                suppressed = edge_strength < config.MIN_EDGE_STRENGTH
                fp_val = self.world.indicators_by_id[fp_id]["value"]
                phrase = _DIRECT_EDGE_PHRASE.get(rel_type, rel_type)
                reason = (
                    f"Domain {phrase} {fp_val}, which is shared by {stats.fanout} domain(s) "
                    f"(strength {edge_strength:.2f})."
                )
                if stats.is_bridge:
                    reason += (
                        f" Bridge {stats.fp_type} ({fp_val}, fanout {stats.fanout}) "
                        "joins unconnected groups."
                    )
                if suppressed:
                    reason += f" Suppressed below {config.MIN_EDGE_STRENGTH:.2f} threshold."
                else:
                    reason += f" {_signal_label(edge_strength)}"

                self.domain_fp_scores[(dom_id, fp_id)] = EdgeScore(
                    source=dom_id,
                    target=fp_id,
                    rel_type=rel_type,
                    evidence_ids=tuple(dict.fromkeys(ev_ids)),
                    strength=edge_strength,
                    flags=tuple(flags),
                    reason=reason,
                    suppressed=suppressed,
                )

        for (d1, d2), rels in self.world.direct_domain_rels.items():
            for r in rels:
                rel_type = str(r["type"])
                strength = config.TYPE_PRIORS[rel_type]
                suppressed = strength < config.MIN_EDGE_STRENGTH
                phrase = _DIRECT_EDGE_PHRASE.get(rel_type, rel_type)
                reason = (
                    f"Weak domain-level signal: {r['source']} {phrase} {r['target']} "
                    f"(prior {strength:.2f} < {config.MIN_EDGE_STRENGTH:.2f})."
                )
                self.direct_domain_scores[(d1, d2, rel_type)] = EdgeScore(
                    source=str(r["source"]),
                    target=str(r["target"]),
                    rel_type=rel_type,
                    evidence_ids=tuple(r["evidence_ids"]),  # type: ignore[arg-type]
                    strength=strength,
                    flags=(),
                    reason=reason,
                    suppressed=suppressed,
                )

    def _compute_corroborated_links(self) -> None:
        """Compute noisy-OR domain-to-domain links across all non-suppressed shared fingerprints."""
        pair_shared_fps: dict[tuple[str, str], list[str]] = {}
        for fp_id, domains in self.world.fingerprint_domains.items():
            if len(domains) < 2:
                continue
            dom_list = sorted(domains)
            for i in range(len(dom_list)):
                d1 = dom_list[i]
                for j in range(i + 1, len(dom_list)):
                    d2 = dom_list[j]
                    pair_shared_fps.setdefault((d1, d2), []).append(fp_id)

        for (d1, d2), fp_ids in pair_shared_fps.items():
            active_fps: list[tuple[str, EdgeScore, EdgeScore, float]] = []
            suppressed_fps: list[tuple[str, EdgeScore, EdgeScore]] = []

            for fp_id in fp_ids:
                e1 = self.domain_fp_scores[(d1, fp_id)]
                e2 = self.domain_fp_scores[(d2, fp_id)]
                if e1.suppressed or e2.suppressed:
                    suppressed_fps.append((fp_id, e1, e2))
                else:
                    path_strength = min(e1.strength, e2.strength)
                    active_fps.append((fp_id, e1, e2, path_strength))

            if not active_fps:
                # Record suppressed domain-pair notice via the strongest suppressed shared fingerprint
                fp_id, e1, e2 = suppressed_fps[0]
                fp_stats = self.fp_stats[fp_id]
                fp_val = self.world.indicators_by_id[fp_id]["value"]
                supp_reason = (
                    f"Shared {fp_stats.fp_type} ({fp_val}, fanout {fp_stats.fanout}) "
                    f"suppressed below {config.MIN_EDGE_STRENGTH:.2f}."
                )
                if fp_stats.is_bridge:
                    supp_reason += " Flagged as bridge_fingerprint."
                if d1 in fp_stats.isolated_domains or d2 in fp_stats.isolated_domains:
                    supp_reason += " One domain is isolated in bridge test."

                self.suppressed_domain_pairs.setdefault(d1, []).append(
                    {
                        "source": d1,
                        "target": d2,
                        "relationship": e1.rel_type,
                        "reason": supp_reason,
                    }
                )
                self.suppressed_domain_pairs.setdefault(d2, []).append(
                    {
                        "source": d2,
                        "target": d1,
                        "relationship": e1.rel_type,
                        "reason": supp_reason,
                    }
                )
                continue

            # Noisy-OR across independent active fingerprint paths
            prod_complement = 1.0
            for _, _, _, s_i in active_fps:
                prod_complement *= 1.0 - s_i
            conf = 1.0 - prod_complement

            flags: list[str] = []
            for fp_id, e1, e2, _ in active_fps:
                fp_stat = self.fp_stats[fp_id]
                crosses_bridge = (
                    fp_stat.is_bridge
                    and fp_stat.bridge_domain_components.get(d1)
                    != fp_stat.bridge_domain_components.get(d2)
                )
                for fl in e1.flags + e2.flags:
                    if fl.startswith("bridge_fingerprint:") and not crosses_bridge:
                        continue
                    if fl not in flags:
                        flags.append(fl)

            # Sort active fingerprints by contribution strength descending
            active_fps.sort(key=lambda item: (-item[3], item[0]))
            primary_fp_id, primary_e1, _, _ = active_fps[0]
            primary_stats = self.fp_stats[primary_fp_id]

            capped = False
            if (
                len(active_fps) == 1
                and primary_stats.fanout > config.SINGLE_HIGH_FANOUT_THRESHOLD
            ):
                if conf > config.SINGLE_HIGH_FANOUT_CAP:
                    conf = config.SINGLE_HIGH_FANOUT_CAP
                    capped = True
                flags.append(
                    f"single_high_fanout_cap: single shared {primary_stats.fp_type} has fanout {primary_stats.fanout} (> {config.SINGLE_HIGH_FANOUT_THRESHOLD})"
                )

            if len(active_fps) > 1:
                flags.append(f"corroborated_by_{len(active_fps)}_signals")

            contributing_signals = tuple(
                {
                    "id": fp_id,
                    "type": self.fp_stats[fp_id].fp_type,
                    "value": self.world.indicators_by_id[fp_id]["value"],
                    "fanout": self.fp_stats[fp_id].fanout,
                }
                for fp_id, _, _, _ in active_fps
            )
            ignored_signals = tuple(
                {
                    "id": fp_id,
                    "type": self.fp_stats[fp_id].fp_type,
                    "value": self.world.indicators_by_id[fp_id]["value"],
                    "fanout": self.fp_stats[fp_id].fanout,
                    "reason": (
                        f"{self.fp_stats[fp_id].fp_type} "
                        f"{self.world.indicators_by_id[fp_id]['value']} "
                        f"(shared by {self.fp_stats[fp_id].fanout} domains) "
                        "ignored as evidence"
                        + (
                            " (only link between unconnected groups)"
                            if self.fp_stats[fp_id].is_bridge
                            else f" (strength {min(e1.strength, e2.strength):.2f} < {config.MIN_EDGE_STRENGTH:.2f})"
                        )
                    ),
                }
                for fp_id, e1, e2 in suppressed_fps
            )

            ev_ids: list[str] = []
            for _, e1, e2, _ in active_fps:
                ev_ids.extend(e1.evidence_ids)
                ev_ids.extend(e2.evidence_ids)
            unique_ev = tuple(dict.fromkeys(ev_ids))

            fp_val = self.world.indicators_by_id[primary_fp_id]["value"]
            rel_phrase = _FP_LINK_PHRASE.get(primary_e1.rel_type, primary_e1.rel_type)
            reason = (
                f"Both domains {rel_phrase} ({fp_val}), which is used by "
                f"{primary_stats.fanout} domains."
            )
            if len(active_fps) > 1:
                reason += f" Corroborated by {len(active_fps)} independent signals."
            if capped:
                reason += f" Single high-fanout link capped at {config.SINGLE_HIGH_FANOUT_CAP:.2f}."
            elif (
                primary_stats.is_bridge
                and primary_stats.bridge_domain_components.get(d1)
                != primary_stats.bridge_domain_components.get(d2)
            ):
                reason += " Bridge fingerprint penalty applied."
            reason += f" {_signal_label(conf)}"

            link_ab = CorroboratedDomainLink(
                domain_a=d1,
                domain_b=d2,
                confidence=conf,
                primary_rel_type=primary_e1.rel_type,
                primary_fp_id=primary_fp_id,
                shared_fp_ids=tuple(item[0] for item in active_fps),
                contributing_signals=contributing_signals,
                ignored_signals=ignored_signals,
                evidence_ids=unique_ev,
                flags=tuple(flags),
                reason=reason,
            )
            link_ba = CorroboratedDomainLink(
                domain_a=d2,
                domain_b=d1,
                confidence=conf,
                primary_rel_type=primary_e1.rel_type,
                primary_fp_id=primary_fp_id,
                shared_fp_ids=link_ab.shared_fp_ids,
                contributing_signals=contributing_signals,
                ignored_signals=ignored_signals,
                evidence_ids=unique_ev,
                flags=tuple(flags),
                reason=reason,
            )
            self.corroborated_adj.setdefault(d1, {})[d2] = link_ab
            self.corroborated_adj.setdefault(d2, {})[d1] = link_ba
