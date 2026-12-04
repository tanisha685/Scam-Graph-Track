"""Deterministic structured case-file builder built over PivotEngine results."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

from backend.engine import config
from backend.engine.graph_builder import DEFAULT_WORLD_DIR
from backend.engine.pivot_engine import PivotEngine


ACTION_ROUTING: dict[str, tuple[str, str]] = {
    "domain": (
        "Domain registrar / hosting provider",
        "Infrastructure review or takedown request for suspected domain",
    ),
    "upi": (
        "Payment service provider / bank risk and compliance desk",
        "Review linked payment handles for suspected misuse",
    ),
    "phone": (
        "Telecom operator",
        "Review suspected numbering resource and subscriber telemetry",
    ),
    "cert_fingerprint": (
        "Hosting provider / certificate authority",
        "Review non-wildcard certificate issuance and consider revocation",
    ),
    "kit_id": (
        "Investigators",
        "Use as search fingerprint to identify newly deployed infrastructure",
    ),
    "tracking_id": (
        "Investigators",
        "Use as search fingerprint to monitor related deployments",
    ),
}


def compute_world_hash(world_dir: Path | str | None = None) -> str:
    """Compute a deterministic SHA-256 digest of the loaded world JSON files."""
    base = Path(world_dir) if world_dir is not None else DEFAULT_WORLD_DIR
    h = hashlib.sha256()
    for fname in ("indicators.json", "relationships.json", "evidence.json"):
        h.update(fname.encode("utf-8"))
        h.update((base / fname).read_bytes())
    return h.hexdigest()


def _collect_pair_evidence(engine: PivotEngine, u: str, v: str, rel_type: str | None = None) -> list[str]:
    """Return real evidence_ids connecting u and v in world/relationships.json."""
    if not engine.world.graph.has_edge(u, v):
        return []
    ev_ids: list[str] = []
    for rel in engine.world.graph[u][v]["relationships"]:
        if rel_type is None or rel["type"] == rel_type:
            ev_ids.extend(rel["evidence_ids"])
    return list(dict.fromkeys(ev_ids))


def build_case(
    engine: PivotEngine,
    seed: str,
    depth: int = config.DEFAULT_DEPTH,
    min_conf: float = config.DEFAULT_MIN_CONF,
    world_dir: Path | str | None = None,
) -> dict[str, object]:
    """Build a single deterministic structured case object from a PivotEngine run."""
    result = engine.pivot(seed, depth=depth, min_conf=min_conf)
    seed_info = result["seed"]
    seed_id = str(seed_info["id"])

    world_hash = compute_world_hash(world_dir)
    id_payload = f"{seed_id}|{depth}|{min_conf:.6f}|{world_hash}".encode("utf-8")
    case_id = "SC-" + hashlib.sha256(id_payload).hexdigest()[:12].upper()

    # Map each indicator to real evidence_ids from active links and path edges
    ind_ev_map: dict[str, list[str]] = {}
    for lnk in result["links"]:
        src = str(lnk["source"])
        tgt = str(lnk["target"])
        ev_list = [str(e) for e in lnk["evidence_ids"]]
        ind_ev_map.setdefault(src, []).extend(ev_list)
        ind_ev_map.setdefault(tgt, []).extend(ev_list)

    for ind in result["indicators"]:
        iid = str(ind["id"])
        path = [str(p) for p in ind["path"]]
        evs = list(ind_ev_map.get(iid, []))
        for i in range(len(path) - 1):
            evs.extend(_collect_pair_evidence(engine, path[i], path[i + 1]))
        ind_ev_map[iid] = list(dict.fromkeys(evs))

    if seed_id not in ind_ev_map or not ind_ev_map[seed_id]:
        seed_evs: list[str] = []
        for nbr in sorted(engine.world.graph.neighbors(seed_id)):
            seed_evs.extend(_collect_pair_evidence(engine, seed_id, nbr))
        ind_ev_map[seed_id] = list(dict.fromkeys(seed_evs))

    # Deduplicate evidence IDs per indicator
    for k in list(ind_ev_map.keys()):
        ind_ev_map[k] = list(dict.fromkeys(ind_ev_map[k]))

    # Findings in 3 tiers
    verified_high: list[dict[str, object]] = []
    probable_medium: list[dict[str, object]] = []
    low_hypotheses: list[dict[str, object]] = []

    for ind in result["indicators"]:
        iid = str(ind["id"])
        entry = {
            "id": iid,
            "type": ind["type"],
            "value": ind["value"],
            "hop": ind["hop"],
            "display_confidence": ind["display_confidence"],
            "confidence_band": ind["confidence_band"],
            "path": list(ind["path"]),
            "evidence_ids": ind_ev_map.get(iid, []),
        }
        band = str(ind["confidence_band"])
        if band == "High":
            verified_high.append(entry)
        elif band == "Medium":
            probable_medium.append(entry)
        else:
            entry["note"] = (
                "Low path confidence (< 0.50); retained only as an unverified hypothesis."
            )
            low_hypotheses.append(entry)

    # Ignored / suppressed signals from suppressed_links and link.ignored_signals
    ignored_records: list[dict[str, object]] = []
    seen_ignored: set[tuple[str, str, str]] = set()

    for sl in result["suppressed_links"]:
        src = str(sl["source"])
        tgt = str(sl["target"])
        rel_type = str(sl["relationship"])
        key = (src, tgt, rel_type)
        if key in seen_ignored:
            continue
        seen_ignored.add(key)
        tgt_ind = engine.world.indicators_by_id[tgt]
        evs = _collect_pair_evidence(engine, src, tgt, rel_type=rel_type)
        ignored_records.append(
            {
                "source": src,
                "target": tgt,
                "target_type": tgt_ind["type"],
                "target_value": tgt_ind["value"],
                "relationship": rel_type,
                "reason": sl["reason"],
                "evidence_ids": evs,
            }
        )

    # Top 15 relationship explanations with cited evidence records
    sorted_links = sorted(
        result["links"],
        key=lambda x: (
            -float(x["display_confidence"]),
            str(x["source"]),
            str(x["target"]),
            str(x["relationship"]),
        ),
    )
    top_links = sorted_links[:15]
    rel_explanations: list[dict[str, object]] = []
    cited_ev_ids: set[str] = set()

    for ind_evs in ind_ev_map.values():
        cited_ev_ids.update(ind_evs)
    for lnk in result["links"]:
        cited_ev_ids.update(str(e) for e in lnk["evidence_ids"])
    for ig in ignored_records:
        cited_ev_ids.update(str(e) for e in ig["evidence_ids"])

    for lnk in top_links:
        src = str(lnk["source"])
        tgt = str(lnk["target"])
        ev_ids = [str(e) for e in lnk["evidence_ids"]]
        ev_records = [engine.world.evidence_by_id[eid] for eid in ev_ids if eid in engine.world.evidence_by_id]
        rel_explanations.append(
            {
                "source": src,
                "source_value": engine.world.indicators_by_id[src]["value"],
                "target": tgt,
                "target_value": engine.world.indicators_by_id[tgt]["value"],
                "relationship": lnk["relationship"],
                "display_confidence": lnk["display_confidence"],
                "confidence_band": lnk["confidence_band"],
                "reason": lnk["reason"],
                "flags": list(lnk["flags"]),
                "contributing_signals": list(lnk.get("contributing_signals", [])),
                "ignored_signals": list(lnk.get("ignored_signals", [])),
                "evidence_ids": ev_ids,
                "evidence_records": ev_records,
            }
        )

    evidence_list = [
        engine.world.evidence_by_id[eid]
        for eid in sorted(cited_ev_ids)
        if eid in engine.world.evidence_by_id
    ]
    if evidence_list:
        generated_date = max(str(ev["observed_at"]) for ev in evidence_list)
    else:
        generated_date = "2026-08-30T00:00:00Z"

    # Timeline (sorted events from first_seen/last_seen + cited evidence observed_at)
    timeline: list[dict[str, object]] = []
    case_ind_ids = [seed_id] + [str(ind["id"]) for ind in result["indicators"]]
    for iid in case_ind_ids:
        ind_obj = engine.world.indicators_by_id[iid]
        evs = ind_ev_map.get(iid, [])
        timeline.append(
            {
                "timestamp": ind_obj["first_seen"],
                "event_kind": "indicator_first_seen",
                "indicator_id": iid,
                "indicator_value": ind_obj["value"],
                "description": f"Synthetic first observation of {ind_obj['type']} {ind_obj['value']}.",
                "evidence_ids": evs,
                "synthetic": True,
            }
        )
        if ind_obj["last_seen"] != ind_obj["first_seen"]:
            timeline.append(
                {
                    "timestamp": ind_obj["last_seen"],
                    "event_kind": "indicator_last_seen",
                    "indicator_id": iid,
                    "indicator_value": ind_obj["value"],
                    "description": f"Synthetic latest observation of {ind_obj['type']} {ind_obj['value']}.",
                    "evidence_ids": evs,
                    "synthetic": True,
                }
            )
    for ev in evidence_list:
        timeline.append(
            {
                "timestamp": str(ev["observed_at"]),
                "event_kind": "scanner_observation",
                "indicator_id": None,
                "indicator_value": None,
                "description": f"[Synthetic] {ev['description']} (source: {ev['source']}).",
                "evidence_ids": [str(ev["id"])],
                "synthetic": True,
            }
        )
    timeline.sort(
        key=lambda item: (
            str(item["timestamp"]),
            str(item["event_kind"]),
            str(item["indicator_id"] or ""),
            str(item["evidence_ids"][0] if item["evidence_ids"] else ""),
        )
    )

    # Who should act on what (ONLY High-confidence indicators; never IP, wildcard cert, or bridge-flagged)
    recommended_actions: list[dict[str, object]] = []
    review_before_acting: list[dict[str, object]] = []
    excluded_from_action: list[dict[str, object]] = []

    for ind in result["indicators"]:
        iid = str(ind["id"])
        itype = str(ind["type"])
        ival = str(ind["value"])
        band = str(ind["confidence_band"])
        evs = ind_ev_map.get(iid, [])

        is_bridge_fp = itype != "domain" and engine.scorer.fp_stats[iid].is_bridge
        if itype == "ip" or is_bridge_fp:
            excluded_from_action.append(
                {
                    "id": iid,
                    "type": itype,
                    "value": ival,
                    "reason": (
                        "Shared infrastructure IP excluded from takedown recommendations to avoid affecting unrelated sites."
                        if itype == "ip"
                        else "Bridge-flagged fingerprint excluded because it joins otherwise unconnected groups."
                    ),
                    "evidence_ids": evs,
                }
            )
            continue

        if itype not in ACTION_ROUTING:
            continue

        recipient, action_text = ACTION_ROUTING[itype]
        if band == "High":
            recommended_actions.append(
                {
                    "indicator_id": iid,
                    "indicator_type": itype,
                    "indicator_value": ival,
                    "display_confidence": ind["display_confidence"],
                    "confidence_band": band,
                    "recipient": recipient,
                    "action": action_text,
                    "evidence_ids": evs,
                }
            )
        elif band == "Medium":
            review_before_acting.append(
                {
                    "indicator_id": iid,
                    "indicator_type": itype,
                    "indicator_value": ival,
                    "display_confidence": ind["display_confidence"],
                    "confidence_band": band,
                    "recipient": recipient,
                    "action": f"Review before acting: {action_text}",
                    "evidence_ids": evs,
                }
            )

    # Ensure excluded_from_action also explains ignored shared-hosting IPs, wildcard certs, and bridge fingerprints
    seen_excluded_ids = {str(item["id"]) for item in excluded_from_action}
    for ig in ignored_records:
        tid = str(ig["target"])
        ttype = str(ig["target_type"])
        if tid in seen_excluded_ids:
            continue
        is_bridge_fp = ttype != "domain" and engine.scorer.fp_stats[tid].is_bridge
        if ttype == "ip" or is_bridge_fp:
            seen_excluded_ids.add(tid)
            excluded_from_action.append(
                {
                    "id": tid,
                    "type": ttype,
                    "value": ig["target_value"],
                    "reason": ig["reason"],
                    "evidence_ids": ig["evidence_ids"],
                }
            )

    # Build top 3 recommended actions up front (prefer distinct indicator types so summary is balanced)
    top_three_actions: list[dict[str, object]] = []
    used_types: set[str] = set()
    for act in recommended_actions:
        t = str(act["indicator_type"])
        if t not in used_types:
            used_types.add(t)
            top_three_actions.append(act)
            if len(top_three_actions) == 3:
                break
    if len(top_three_actions) < 3:
        used_ids = {str(a["indicator_id"]) for a in top_three_actions}
        for act in recommended_actions:
            if str(act["indicator_id"]) not in used_ids:
                top_three_actions.append(act)
                used_ids.add(str(act["indicator_id"]))
                if len(top_three_actions) == 3:
                    break

    # Executive summary (plain language, <= 150 words, no jargon, no forbidden words)
    type_counts = Counter(str(ind["type"]) for ind in result["indicators"])
    counts_phrase = ", ".join(f"{cnt} {t}" for t, cnt in sorted(type_counts.items())) or "0 indicators"
    strongest_desc = "No active links exceeded the threshold."
    strongest_evs: list[str] = []
    if top_links:
        best = top_links[0]
        src_v = engine.world.indicators_by_id[str(best["source"])]["value"]
        tgt_v = engine.world.indicators_by_id[str(best["target"])]["value"]
        strongest_desc = (
            f"The strongest link connects {src_v} and {tgt_v} "
            f"({best['confidence_band']} confidence, {best['display_confidence']:.2f}) "
            f"because {best['reason']}"
        )
        strongest_evs = [str(e) for e in best["evidence_ids"]]

    summary_lines = [
        f"Starting from {seed_info['value']}, this synthetic investigation identified "
        f"{len(result['indicators'])} likely related indicators ({counts_phrase}) across {len(result['links'])} active links.",
        strongest_desc,
        f"The engine deliberately ignored {len(ignored_records)} weak or shared-infrastructure clues "
        "(such as shared hosting IPs, wildcard certificates, or bridge fingerprints) so unrelated sites are not linked.",
    ]
    if top_three_actions:
        act_bits = [
            f"({idx + 1}) {a['recipient']}: {a['action']} ({a['indicator_value']})"
            for idx, a in enumerate(top_three_actions)
        ]
        summary_lines.append("Recommended actions: " + "; ".join(act_bits) + ".")
    else:
        summary_lines.append(
            "Recommended actions: No High-confidence indicators met action criteria; review Medium items first."
        )

    summary_text = " ".join(summary_lines)
    # Enforce <= 150 words cap cleanly if counts/reasons make it slightly long
    words = summary_text.split()
    if len(words) > 150:
        summary_text = " ".join(words[:147]).rstrip(".,;:") + "..."

    limitations = [
        {
            "topic": "Meaning of confidence",
            "detail": (
                "Confidence bands (High >= 0.75, Medium 0.50-0.75, Low < 0.50; displayed scores capped at 0.95) "
                "measure structural infrastructure correlation within this dataset, not proof of intent or attribution."
            ),
            "evidence_ids": strongest_evs or ind_ev_map.get(seed_id, [])[:3],
        },
        {
            "topic": "Synthetic dataset",
            "detail": (
                "All domains (.example), IP addresses, phone numbers, payment handles, emails, and timestamps in this report are synthetic."
            ),
            "evidence_ids": ind_ev_map.get(seed_id, [])[:3],
        },
        {
            "topic": "Decoy handling",
            "detail": (
                "Shared hosting IPs, wildcard certificates, bridge-flagged kits or tracking IDs, and lookalike names are "
                "suppressed or penalised so unrelated infrastructure is excluded from findings and actions."
            ),
            "evidence_ids": [
                eid
                for ig in ignored_records[:3]
                for eid in ig["evidence_ids"][:1]
            ] or ind_ev_map.get(seed_id, [])[:2],
        },
        {
            "topic": "Infrastructure only",
            "detail": (
                "This report covers technical infrastructure indicators only; no individuals or real identities are identified."
            ),
            "evidence_ids": ind_ev_map.get(seed_id, [])[:2],
        },
    ]

    return {
        "schema_version": "1.0.0",
        "header": {
            "case_id": case_id,
            "seed": seed_info,
            "parameters": result["params"],
            "generated_date": generated_date,
            "notice": "All data in this report is synthetic.",
        },
        "executive_summary": {
            "text": summary_text,
            "word_count": len(summary_text.split()),
            "counts_by_type": dict(sorted(type_counts.items())),
            "active_link_count": len(result["links"]),
            "ignored_clue_count": len(ignored_records),
            "strongest_link_evidence_ids": strongest_evs,
            "recommended_actions": top_three_actions,
        },
        "findings": {
            "verified_high": verified_high,
            "probable_medium": probable_medium,
            "weak_or_ignored": {
                "low_confidence_indicators": low_hypotheses,
                "suppressed_signals": ignored_records,
            },
        },
        "indicators": [
            {
                **ind,
                "evidence_ids": ind_ev_map.get(str(ind["id"]), []),
            }
            for ind in result["indicators"]
        ],
        "links": result["links"],
        "relationship_explanations": rel_explanations,
        "evidence": evidence_list,
        "timeline": timeline,
        "who_should_act": {
            "recommended_actions": recommended_actions,
            "review_before_acting": review_before_acting,
            "excluded_from_action": excluded_from_action,
        },
        "actions": recommended_actions,
        "limitations": limitations,
    }
