"""Deterministic investigation replay builder producing step-by-step plain-language narration."""

from __future__ import annotations

from collections import Counter

from backend.reports.case_builder import ACTION_ROUTING


_ORDINAL_ROUNDS: dict[int, str] = {
    1: "first",
    2: "second",
    3: "third",
    4: "fourth",
    5: "fifth",
    6: "sixth",
}

_TYPE_NOUNS: dict[str, tuple[str, str]] = {
    "domain": ("suspected domain", "suspected domains"),
    "upi": ("payment handle", "payment handles"),
    "phone": ("phone number", "phone numbers"),
    "cert_fingerprint": ("TLS certificate", "TLS certificates"),
    "kit_id": ("phishing kit", "phishing kits"),
    "tracking_id": ("tracking code", "tracking codes"),
    "email": ("registration email", "registration emails"),
    "ip": ("IP address", "IP addresses"),
}

_SEED_NOUNS: dict[str, str] = {
    "domain": "domain",
    "upi": "UPI handle",
    "phone": "phone number",
    "cert_fingerprint": "TLS certificate",
    "kit_id": "phishing kit",
    "tracking_id": "tracking code",
    "email": "registration email",
    "ip": "IP address",
}

_SEED_EXPLANATIONS: dict[str, str] = {
    "upi": (
        "A payment handle is usually reused across many fake sites, so we look for "
        "other sites that collect money into it, and for phone numbers or kits they share."
    ),
    "domain": (
        "A suspected domain often shares certificates, phishing kits, tracking codes, "
        "payment handles, or phone numbers with related sites."
    ),
    "phone": (
        "A phone number displayed on suspected pages often links domains and "
        "payment handles run by the same operation."
    ),
    "cert_fingerprint": (
        "A dedicated TLS certificate can link related sites unless it is a wildcard "
        "certificate shared across unrelated sites."
    ),
    "kit_id": (
        "A phishing kit signature often connects sites built from the same template, "
        "though shared kits must still be checked against separate payment handles."
    ),
    "tracking_id": (
        "A tracking code embedded in page markup can connect related sites when not "
        "shared by a third-party agency."
    ),
    "email": (
        "A registration email often links waves of suspected domains registered "
        "by the same operator."
    ),
    "ip": (
        "An IP address can point to related sites only when it is not a shared "
        "hosting server used by unrelated sites."
    ),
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

_RECIPIENT_SUMMARY_GROUPS: dict[str, tuple[str, str]] = {
    "domain": ("Registrar and hosting providers", "review"),
    "upi": ("Bank risk desks", "review"),
    "phone": ("Telecom operators", "review"),
    "cert_fingerprint": ("Hosting providers and certificate authorities", "review"),
    "kit_id": ("Investigators", "track"),
    "tracking_id": ("Investigators", "track"),
}


def pluralize(count: int, singular: str, plural: str | None = None) -> str:
    """Format an integer count with the singular or plural noun."""
    word = singular if count == 1 else (plural or f"{singular}s")
    return f"{count} {word}"


def indefinite_article(phrase: str) -> str:
    """Return 'a' or 'an' for a phrase based on spoken initial sound."""
    clean = phrase.strip()
    if not clean:
        return "a"
    upper = clean.upper()
    if upper.startswith(("UPI", "URL", "USER", "UNI")):
        return "a"
    if upper.startswith(("IP", "HTML", "HTTP")):
        return "an"
    return "an" if clean[0].lower() in {"a", "e", "i", "o", "u"} else "a"


def with_indefinite(phrase: str) -> str:
    """Prefix a phrase with 'a' or 'an'."""
    return f"{indefinite_article(phrase)} {phrase}"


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


def _round_label(hop: int) -> tuple[str, str]:
    word = _ORDINAL_ROUNDS.get(hop)
    if word:
        return f"{word.capitalize()} round of connections", f"In the {word} round"
    return f"Round {hop} of connections", f"In round {hop}"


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
    seed_noun = _SEED_NOUNS.get(seed_type, "indicator")
    seed_explain = _SEED_EXPLANATIONS.get(
        seed_type,
        f"{with_indefinite(seed_noun).capitalize()} helps connect likely related infrastructure.",
    )
    seed_incident_evs: list[str] = []
    for e in graph_edges:
        if e["source"] == seed_id or e["target"] == seed_id:
            seed_incident_evs.extend(str(eid) for eid in e.get("evidence_ids", []))
    seed_narrative = _cap_words(
        f"Starting from the {seed_noun} {seed_val}. {seed_explain}"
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

    # Steps 2..N: One step per hop round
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

        group_counts: Counter[str] = Counter()
        for n in hop_nodes:
            nid = str(n["id"])
            ntype = str(n["type"])
            ind_obj = ind_by_id.get(nid, {})
            path = [str(p) for p in ind_obj.get("path", [])]

            if ntype != "domain":
                phrase = _FINGERPRINT_PHRASES.get(ntype, "shared signal")
            elif len(path) >= 2:
                pivot_id = path[-2]
                pivot_type = str(node_by_id.get(pivot_id, {}).get("type", ""))
                if not pivot_type and pivot_id == seed_id:
                    pivot_type = seed_type
                phrase = _FINGERPRINT_PHRASES.get(pivot_type, "")
                if not phrase:
                    for re_item in rel_edges_for_hop:
                        if re_item["source"] == nid or re_item["target"] == nid:
                            phrase = _FINGERPRINT_PHRASES.get(
                                str(re_item["relationship"]), "shared signal"
                            )
                            break
                if not phrase:
                    phrase = "shared signal"
            else:
                phrase = "shared signal"
            group_counts[phrase] += 1

        group_bits = [
            f"{cnt} via {with_indefinite(phrase) if not phrase.startswith('same ') else 'the ' + phrase}"
            for phrase, cnt in group_counts.most_common(4)
        ]
        groups_text = ", ".join(group_bits)
        split_text = _band_split_text(hop_nodes)
        round_title, round_lead = _round_label(hop)
        found_phrase = pluralize(len(hop_nodes), "likely related indicator")

        hop_narrative = _cap_words(
            f"{round_lead}, we found {found_phrase} ({split_text}): {groups_text}."
        )
        steps.append(
            {
                "step": len(steps) + 1,
                "title": round_title,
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
        clues_narrative = "No weak or shared-infrastructure clues were set aside in this case."
    else:
        reason_parts: list[str] = []
        if ip_edge_count:
            ip_preview = ", ".join(sorted(ip_targets)[:3])
            reason_parts.append(
                f"{pluralize(ip_edge_count, 'shared-hosting IP link')} ({ip_preview})"
            )
        if cert_edge_count:
            reason_parts.append(
                f"{pluralize(cert_edge_count, 'wildcard certificate link')} shared by unrelated sites"
            )
        if bridge_edge_count:
            reason_parts.append(
                f"{pluralize(bridge_edge_count, 'bridge fingerprint link')} across unconnected groups"
            )
        if weak_other_count:
            reason_parts.append(
                f"{pluralize(weak_other_count, 'weak name or registrar link')}"
            )

        clues_narrative = _cap_words(
            f"Ignored as weak evidence ({pluralize(len(suppressed_edges), 'clue')}): "
            + "; ".join(reason_parts)
            + ". None were treated as proof."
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

    # Step d: Summary (counts by type, strongest link, next steps grouped by recipient type with counts)
    compact_nouns: dict[str, tuple[str, str]] = {
        "domain": ("domain", "domains"),
        "upi": ("UPI", "UPIs"),
        "phone": ("phone", "phones"),
        "cert_fingerprint": ("cert", "certs"),
        "kit_id": ("kit", "kits"),
        "tracking_id": ("tracking code", "tracking codes"),
        "email": ("email", "emails"),
        "ip": ("IP", "IPs"),
    }
    type_counts = Counter(str(ind["type"]) for ind in indicators)
    count_parts = [
        pluralize(cnt, *compact_nouns.get(t, (t, f"{t}s")))
        for t, cnt in sorted(type_counts.items())
    ]
    counts_phrase = ", ".join(count_parts) or "0 indicators"

    sorted_links = sorted(
        links,
        key=lambda x: (-float(x["display_confidence"]), str(x["source"]), str(x["target"])),
    )
    summary_evs: list[str] = []
    strongest_text = "No active links met the threshold."
    if sorted_links:
        best = sorted_links[0]
        summary_evs.extend(str(ev) for ev in best.get("evidence_ids", []))
        src_val = node_by_id.get(str(best["source"]), {}).get("value", best["source"])
        tgt_val = node_by_id.get(str(best["target"]), {}).get("value", best["target"])
        rel_phrase = _FINGERPRINT_PHRASES.get(str(best["relationship"]), str(best["relationship"]))
        strongest_text = (
            f"Strongest link: {src_val} and {tgt_val} via {with_indefinite(rel_phrase)} "
            f"({best['confidence_band']})."
        )

    # Group High-confidence non-IP, non-bridge indicators by recipient type with counts
    suppressed_targets = {str(se.get("target", "")) for se in suppressed_edges}
    high_counts_by_type: Counter[str] = Counter()
    for ind in indicators:
        if ind.get("confidence_band") != "High":
            continue
        itype = str(ind["type"])
        iid = str(ind["id"])
        if itype == "ip" or itype not in ACTION_ROUTING:
            continue
        if iid in suppressed_targets:
            continue
        high_counts_by_type[itype] += 1

    action_lines: list[str] = []
    # Group kit_id and tracking_id together if both are under Investigators
    ordered_types = ["domain", "upi", "phone", "cert_fingerprint", "kit_id", "tracking_id"]
    investigator_total = high_counts_by_type.get("kit_id", 0) + high_counts_by_type.get("tracking_id", 0)
    investigator_added = False

    for itype in ordered_types:
        cnt = high_counts_by_type.get(itype, 0)
        if cnt == 0:
            continue
        recipient, verb = _RECIPIENT_SUMMARY_GROUPS[itype]
        if itype in {"kit_id", "tracking_id"}:
            if investigator_added:
                continue
            investigator_added = True
            noun_text = pluralize(investigator_total, "search fingerprint")
            action_lines.append(f"{recipient}: {verb} {noun_text}")
        else:
            sing, plur = _TYPE_NOUNS[itype]
            action_lines.append(f"{recipient}: {verb} {pluralize(cnt, sing, plur)}")
        if len(action_lines) == 3:
            break

    if action_lines:
        actions_text = "Next: " + " ".join(
            f"({idx + 1}) {line}." for idx, line in enumerate(action_lines)
        )
    else:
        actions_text = "Next: review probable items before acting."

    summary_narrative = _cap_words(
        f"Found {pluralize(len(indicators), 'indicator')}: {counts_phrase}. "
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
