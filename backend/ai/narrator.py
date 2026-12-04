"""Deterministic investigation replay builder producing step-by-step plain-language narration."""

from __future__ import annotations

from collections import Counter

from backend.reports.case_builder import ACTION_ROUTING


_SEED_EVIDENCE_HINTS: dict[str, str] = {
    "domain": "DNS resolution, TLS certificates, page kits, tracking codes, payment handles, and contact details",
    "upi": "checkout payment links from suspected domains and shared operational infrastructure",
    "phone": "displayed support numbers across suspected domains and linked payment handles",
    "ip": "passive DNS host records and co-hosted domain infrastructure",
    "cert_fingerprint": "TLS handshake certificates presented across related domains",
    "kit_id": "page-source kit signatures embedded across related deployments",
    "tracking_id": "HTML telemetry identifiers embedded across related pages",
    "email": "domain registration records and shared contact handles",
}

_FINGERPRINT_PHRASES: dict[str, str] = {
    "upi": "shared payment ID",
    "collects_payment_to": "shared payment ID",
    "phone": "shared phone number",
    "displays_phone": "shared phone number",
    "kit_id": "same phishing kit",
    "uses_kit": "same phishing kit",
    "tracking_id": "same tracking code",
    "uses_tracking_id": "same tracking code",
    "cert_fingerprint": "same certificate",
    "uses_cert": "same certificate",
    "email": "same registration email",
    "registered_with_email": "same registration email",
    "ip": "shared IP",
    "resolves_to": "shared IP",
}


def _cap_words(text: str, max_words: int = 60) -> str:
    words = text.split()
    if len(words) <= max_words:
        return text
    return " ".join(words[: max_words - 1]).rstrip(".,;:") + "."


def _band_split_text(items: list[dict[str, object]]) -> str:
    counts = Counter(str(item.get("confidence_band", "Low")) for item in items)
    parts = []
    for band in ("High", "Medium", "Low"):
        if counts.get(band, 0) > 0:
            parts.append(f"{counts[band]} {band}")
    return ", ".join(parts) if parts else "0"


def build_replay(result: dict[str, object]) -> list[dict[str, object]]:
    """Build deterministic replay steps from an /api/investigate result (including graph)."""
    seed_info = result["seed"]
    seed_id = str(seed_info["id"])
    seed_type = str(seed_info["type"])
    seed_val = str(seed_info["value"])

    graph = result["graph"]
    graph_nodes: list[dict[str, object]] = list(graph.get("nodes", []))
    graph_edges: list[dict[str, object]] = list(graph.get("edges", []))
    suppressed_edges: list[dict[str, object]] = list(graph.get("suppressed_edges", []))
    indicators: list[dict[str, object]] = list(result.get("indicators", []))
    links: list[dict[str, object]] = list(result.get("links", []))

    node_by_id: dict[str, dict[str, object]] = {str(n["id"]): n for n in graph_nodes}
    ind_by_id: dict[str, dict[str, object]] = {str(i["id"]): i for i in indicators}

    steps: list[dict[str, object]] = []
    revealed_nodes: set[str] = {seed_id}
    revealed_edges: set[str] = set()

    # Step 1: Seed identified
    seed_hint = _SEED_EVIDENCE_HINTS.get(seed_type, "observed infrastructure links")
    seed_incident_evs: list[str] = []
    for e in graph_edges:
        if e["source"] == seed_id or e["target"] == seed_id:
            seed_incident_evs.extend(str(eid) for eid in e.get("evidence_ids", []))
    seed_narrative = _cap_words(
        f"Starting from {seed_type} seed {seed_val}. Investigations on a {seed_type} typically attach "
        f"{seed_hint} to locate likely related infrastructure."
    )
    steps.append(
        {
            "step": 1,
            "title": "Seed identified",
            "narrative": seed_narrative,
            "node_ids": [seed_id],
            "edge_ids": [],
            "suppressed_edge_ids": [],
            "evidence_ids": list(dict.fromkeys(seed_incident_evs)),
        }
    )

    # Step 2..N: One step per hop level present among discovered nodes
    nodes_by_hop: dict[int, list[dict[str, object]]] = {}
    for n in graph_nodes:
        nid = str(n["id"])
        if nid == seed_id:
            continue
        hop = int(n.get("hop", 1))
        nodes_by_hop.setdefault(hop, []).append(n)

    for hop in sorted(nodes_by_hop.keys()):
        hop_nodes = sorted(nodes_by_hop[hop], key=lambda item: str(item["id"]))
        hop_node_ids = [str(n["id"]) for n in hop_nodes]
        revealed_nodes.update(hop_node_ids)

        hop_edge_ids: list[str] = []
        hop_evs: list[str] = []
        rel_edges_for_hop: list[dict[str, object]] = []

        for e in graph_edges:
            eid = str(e["id"])
            if eid in revealed_edges:
                continue
            if str(e["source"]) in revealed_nodes and str(e["target"]) in revealed_nodes:
                revealed_edges.add(eid)
                hop_edge_ids.append(eid)
                rel_edges_for_hop.append(e)
                hop_evs.extend(str(ev) for ev in e.get("evidence_ids", []))

        # Group discovered hop indicators by the connecting fingerprint phrase
        group_counts: Counter[str] = Counter()
        for n in hop_nodes:
            nid = str(n["id"])
            ntype = str(n["type"])
            ind_obj = ind_by_id.get(nid, {})
            path = [str(p) for p in ind_obj.get("path", [])]

            if ntype != "domain":
                phrase = _FINGERPRINT_PHRASES.get(ntype, ntype)
            elif len(path) >= 2:
                pivot_id = path[-2]
                pivot_type = str(node_by_id.get(pivot_id, {}).get("type", ""))
                if not pivot_type and pivot_id == seed_id:
                    pivot_type = seed_type
                phrase = _FINGERPRINT_PHRASES.get(pivot_type, "")
                if not phrase:
                    for re_item in rel_edges_for_hop:
                        if re_item["source"] == nid or re_item["target"] == nid:
                            phrase = _FINGERPRINT_PHRASES.get(str(re_item["relationship"]), "shared signal")
                            break
                if not phrase:
                    phrase = "shared fingerprint"
            else:
                phrase = "shared fingerprint"
            group_counts[phrase] += 1

        group_bits = [f"{cnt} via {phrase}" for phrase, cnt in group_counts.most_common(4)]
        groups_text = ", ".join(group_bits)
        split_text = _band_split_text(hop_nodes)

        hop_narrative = _cap_words(
            f"At hop {hop}, discovered {len(hop_nodes)} likely related indicator(s) ({split_text}): "
            f"{groups_text}."
        )
        steps.append(
            {
                "step": len(steps) + 1,
                "title": f"Hop {hop} expansion",
                "narrative": hop_narrative,
                "node_ids": hop_node_ids,
                "edge_ids": hop_edge_ids,
                "suppressed_edge_ids": [],
                "evidence_ids": list(dict.fromkeys(hop_evs)),
            }
        )

    # Step c: Clues set aside (suppressed edges)
    supp_ids = [str(se["id"]) for se in suppressed_edges]
    supp_evs: list[str] = []
    ip_targets: set[str] = set()
    ip_edge_count = 0
    cert_edge_count = 0
    bridge_edge_count = 0
    weak_other_count = 0

    for se in suppressed_edges:
        supp_evs.extend(str(ev) for ev in se.get("evidence_ids", []))
        rel = str(se.get("relationship", ""))
        reason_l = str(se.get("reason", "")).lower()
        tgt = str(se.get("target", ""))
        if rel == "resolves_to" or tgt.startswith("ip_"):
            ip_edge_count += 1
            ip_targets.add(tgt)
        elif rel == "uses_cert" or tgt.startswith("cert_"):
            cert_edge_count += 1
        elif "bridge" in reason_l or "unconnected groups" in reason_l:
            bridge_edge_count += 1
        else:
            weak_other_count += 1

    if not suppressed_edges:
        clues_narrative = "No weak or shared-infrastructure clues required suppression in this graph."
    else:
        reason_parts: list[str] = []
        if ip_edge_count:
            ip_preview = ", ".join(sorted(ip_targets)[:3])
            reason_parts.append(
                f"{ip_edge_count} shared-hosting IP links ({ip_preview})"
            )
        if cert_edge_count:
            reason_parts.append(
                f"{cert_edge_count} wildcard certificate links shared by many unrelated sites"
            )
        if bridge_edge_count:
            reason_parts.append(
                f"{bridge_edge_count} bridge-flagged fingerprint links between unconnected groups"
            )
        if weak_other_count:
            reason_parts.append(f"{weak_other_count} weak domain-name or registrar links")

        clues_narrative = _cap_words(
            f"Ignored as weak evidence ({len(suppressed_edges)} edges): "
            + "; ".join(reason_parts)
            + ". Excluded so unrelated sites are not treated as proof."
        )

    steps.append(
        {
            "step": len(steps) + 1,
            "title": "Clues set aside",
            "narrative": clues_narrative,
            "node_ids": [],
            "edge_ids": [],
            "suppressed_edge_ids": supp_ids,
            "evidence_ids": list(dict.fromkeys(supp_evs)),
        }
    )

    # Step d: Summary (counts by type, strongest link, three next steps in case-file wording)
    type_counts = Counter(str(ind["type"]) for ind in indicators)
    short_type_labels = {
        "cert_fingerprint": "cert",
        "tracking_id": "tracking",
        "kit_id": "kit",
        "upi": "UPI",
    }
    counts_phrase = ", ".join(
        f"{cnt} {short_type_labels.get(t, t)}" for t, cnt in sorted(type_counts.items())
    ) or "0 indicators"

    sorted_links = sorted(
        links,
        key=lambda x: (-float(x["display_confidence"]), str(x["source"]), str(x["target"])),
    )
    summary_evs: list[str] = []
    strongest_text = "No active links met threshold."
    if sorted_links:
        best = sorted_links[0]
        summary_evs.extend(str(ev) for ev in best.get("evidence_ids", []))
        src_val = node_by_id.get(str(best["source"]), {}).get("value", best["source"])
        tgt_val = node_by_id.get(str(best["target"]), {}).get("value", best["target"])
        rel_phrase = _FINGERPRINT_PHRASES.get(str(best["relationship"]), str(best["relationship"]))
        strongest_text = (
            f"Top link: {src_val} & {tgt_val} ({rel_phrase}, {best['confidence_band']})."
        )

    # Top 3 next steps using case-file recipient & action wording (High-confidence, non-IP)
    short_actions: dict[str, str] = {
        "domain": "Registrar/hosting: review",
        "upi": "Payment/bank desk: review",
        "phone": "Telecom: review",
        "cert_fingerprint": "Hosting/CA: review",
        "kit_id": "Investigators: track",
        "tracking_id": "Investigators: track",
    }
    high_actionables = [
        ind
        for ind in indicators
        if ind.get("confidence_band") == "High" and str(ind["type"]) in ACTION_ROUTING
    ]
    chosen_actions: list[dict[str, object]] = []
    seen_types: set[str] = set()
    for ind in high_actionables:
        itype = str(ind["type"])
        if itype not in seen_types:
            seen_types.add(itype)
            chosen_actions.append(ind)
            if len(chosen_actions) == 3:
                break
    if len(chosen_actions) < 3:
        chosen_ids = {str(x["id"]) for x in chosen_actions}
        for ind in high_actionables:
            if str(ind["id"]) not in chosen_ids:
                chosen_actions.append(ind)
                chosen_ids.add(str(ind["id"]))
                if len(chosen_actions) == 3:
                    break

    if chosen_actions:
        actions_text = "Next: " + "; ".join(
            f"({idx + 1}) {short_actions[str(ind['type'])]} {ind['value']}"
            for idx, ind in enumerate(chosen_actions)
        ) + "."
    else:
        actions_text = "Next: review Medium indicators before acting."

    summary_narrative = _cap_words(
        f"Found {len(indicators)} likely related ({counts_phrase}). "
        f"{strongest_text} {actions_text}"
    )

    steps.append(
        {
            "step": len(steps) + 1,
            "title": "Summary",
            "narrative": summary_narrative,
            "node_ids": [],
            "edge_ids": [],
            "suppressed_edge_ids": [],
            "evidence_ids": list(dict.fromkeys(summary_evs)),
        }
    )

    return steps
