"""Deterministic structured case-file builder built over PivotEngine results."""

from __future__ import annotations

import hashlib
from collections import Counter
from pathlib import Path

from backend.engine import config
from backend.engine.confidence import confidence_band
from backend.engine.graph_builder import DEFAULT_WORLD_DIR
from backend.engine.pivot_engine import PivotEngine


ACTION_ROUTING: dict[str, tuple[str, str]] = {
    "domain": (
        "Registrar and hosting providers",
        "review suspected domains for infrastructure takedown",
    ),
    "upi": (
        "Bank risk desks",
        "review linked payment handles",
    ),
    "phone": (
        "Telecom operators",
        "review suspected phone numbers",
    ),
    "cert_fingerprint": (
        "Hosting providers and certificate authorities",
        "review non-wildcard TLS certificates",
    ),
    "kit_id": (
        "Investigators",
        "use phishing kits as search fingerprints",
    ),
    "tracking_id": (
        "Investigators",
        "use tracking codes as search fingerprints",
    ),
}

_CASE_TYPE_NOUNS: dict[str, tuple[str, str]] = {
    "domain": ("suspected domain", "suspected domains"),
    "upi": ("payment handle", "payment handles"),
    "phone": ("phone number", "phone numbers"),
    "cert_fingerprint": ("TLS certificate", "TLS certificates"),
    "kit_id": ("phishing kit", "phishing kits"),
    "tracking_id": ("tracking code", "tracking codes"),
    "email": ("registration email", "registration emails"),
    "ip": ("IP address", "IP addresses"),
}

_TIE_PHRASES: dict[str, str] = {
    "collects_payment_to": "shared payment IDs",
    "displays_phone": "shared phone numbers",
    "uses_kit": "a shared phishing kit",
    "uses_tracking_id": "shared tracking codes",
    "uses_cert": "shared TLS certificates",
    "registered_with_email": "shared registration emails",
}


def _plural(count: int, singular: str, plural: str | None = None) -> str:
    word = singular if count == 1 else (plural or f"{singular}s")
    return f"{count} {word}"


def compute_world_hash(world_dir: Path | str | None = None) -> str:
    """Compute a deterministic SHA-256 digest of the loaded world JSON files."""
    base = Path(world_dir) if world_dir is not None else DEFAULT_WORLD_DIR
    h = hashlib.sha256()
    for fname in ("indicators.json", "relationships.json", "evidence.json"):
        h.update(fname.encode("utf-8"))
        h.update((base / fname).read_bytes())
    return h.hexdigest()


def _collect_pair_evidence(
    engine: PivotEngine, u: str, v: str, rel_type: str | None = None
) -> list[str]:
    """Return real evidence_ids connecting u and v in world/relationships.json."""
    if not engine.world.graph.has_edge(u, v):
        return []
    ev_ids: list[str] = []
    for rel in engine.world.graph[u][v]["relationships"]:
        if rel_type is None or rel["type"] == rel_type:
            ev_ids.extend(rel["evidence_ids"])
    return list(dict.fromkeys(ev_ids))


def format_display_path(raw_path: list[str], engine: PivotEngine) -> str:
    """Format a hop path as seed -> fingerprint -> indicator with zero repeated nodes."""
    if not raw_path:
        return ""
    by_id = engine.world.indicators_by_id
    if len(raw_path) == 1:
        return by_id[raw_path[0]]["value"]

    # Collapse consecutive hops that reuse the same pivot fingerprint
    # e.g. [dom_a, fp, dom_b, fp, dom_c] -> [dom_a, fp, dom_c]
    collapsed: list[str] = list(raw_path)
    changed = True
    while changed:
        changed = False
        i = 0
        while i + 4 < len(collapsed):
            if (
                by_id[collapsed[i + 1]]["type"] != "domain"
                and collapsed[i + 1] == collapsed[i + 3]
            ):
                collapsed = collapsed[: i + 2] + collapsed[i + 4 :]
                changed = True
                break
            i += 1

    # Remove any remaining duplicate node IDs while preserving order
    unique_nodes: list[str] = []
    seen: set[str] = set()
    for nid in collapsed:
        if nid not in seen:
            seen.add(nid)
            unique_nodes.append(nid)

    parts: list[str] = []
    for idx, nid in enumerate(unique_nodes):
        ind = by_id[nid]
        if idx > 0 and ind["type"] != "domain":
            parts.append(f"{ind['value']} ({ind['type']})")
        elif idx == 0 and ind["type"] != "domain":
            parts.append(f"{ind['value']} ({ind['type']})")
        else:
            parts.append(ind["value"])
    return " -> ".join(parts)


def _lookup_edge_score(engine: PivotEngine, src: str, tgt: str, rel_type: str):
    src_type = engine.world.indicators_by_id[src]["type"]
    tgt_type = engine.world.indicators_by_id[tgt]["type"]
    if src_type == "domain" and tgt_type != "domain":
        return engine.scorer.domain_fp_scores[(src, tgt)]
    if tgt_type == "domain" and src_type != "domain":
        return engine.scorer.domain_fp_scores[(tgt, src)]
    pair = (src, tgt) if src < tgt else (tgt, src)
    return engine.scorer.direct_domain_scores[(pair[0], pair[1], rel_type)]


def _group_actions_by_recipient(
    items: list[dict[str, object]], annex_label: str, prefix: str = ""
) -> list[dict[str, object]]:
    grouped: dict[str, dict[str, object]] = {}
    for item in items:
        rec = str(item["recipient"])
        itype = str(item["indicator_type"])
        if rec not in grouped:
            grouped[rec] = {
                "recipient": rec,
                "types": Counter(),
                "count": 0,
                "annex": annex_label,
                "action_base": str(item["action"]),
                "top_examples": [],
                "evidence_ids": [],
            }
        g = grouped[rec]
        g["types"][itype] += 1
        g["count"] += 1
        if len(g["top_examples"]) < 3:
            val = str(item["indicator_value"])
            if val not in g["top_examples"]:
                g["top_examples"].append(val)
        g["evidence_ids"].extend(item["evidence_ids"])

    out: list[dict[str, object]] = []
    for rec, g in grouped.items():
        type_bits = [
            _plural(cnt, *_CASE_TYPE_NOUNS.get(t, (t, f"{t}s")))
            for t, cnt in sorted(g["types"].items())
        ]
        target_desc = ", ".join(type_bits)
        summary_line = f"{prefix}{rec}: review {target_desc} ({annex_label})."
        out.append(
            {
                "recipient": rec,
                "count": g["count"],
                "target_summary": target_desc,
                "top_examples": list(g["top_examples"]),
                "annex": annex_label,
                "summary_line": summary_line,
                "evidence_ids": list(dict.fromkeys(g["evidence_ids"]))[:25],
            }
        )
    out.sort(key=lambda x: (-int(x["count"]), str(x["recipient"])))
    return out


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

    # Collect direct original relationships (fingerprint <-> domain) among discovered nodes
    discovered_ids = {seed_id} | {str(ind["id"]) for ind in result["indicators"]}
    original_relationships: list[dict[str, object]] = []
    ind_ev_map: dict[str, list[str]] = {}

    for rel in engine.world.relationships:
        src = str(rel["source"])
        tgt = str(rel["target"])
        if not (src in discovered_ids and tgt in discovered_ids):
            continue
        edge_score = _lookup_edge_score(engine, src, tgt, str(rel["type"]))
        if edge_score.suppressed:
            continue
        ev_list = [str(e) for e in rel["evidence_ids"]]
        ind_ev_map.setdefault(src, []).extend(ev_list)
        ind_ev_map.setdefault(tgt, []).extend(ev_list)
        original_relationships.append(
            {
                "id": rel["id"],
                "source": src,
                "target": tgt,
                "relationship": rel["type"],
                "strength": round(edge_score.strength, 6),
                "confidence_band": confidence_band(edge_score.strength),
                "evidence_ids": ev_list,
            }
        )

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

    for k in list(ind_ev_map.keys()):
        ind_ev_map[k] = list(dict.fromkeys(ind_ev_map[k]))

    # Findings in 3 tiers with clean display_path
    verified_high: list[dict[str, object]] = []
    probable_medium: list[dict[str, object]] = []
    low_hypotheses: list[dict[str, object]] = []

    for ind in result["indicators"]:
        iid = str(ind["id"])
        dpath = format_display_path([str(p) for p in ind["path"]], engine)
        entry = {
            "id": iid,
            "type": ind["type"],
            "value": ind["value"],
            "hop": ind["hop"],
            "display_confidence": ind["display_confidence"],
            "confidence_band": ind["confidence_band"],
            "display_path": dpath,
            "evidence_ids": ind_ev_map.get(iid, [])[:8],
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

    # Ignored / suppressed signals from suppressed_links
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

    # Keep top 100 corroborated links + totals for compact JSON (< 400 KB)
    sorted_links = sorted(
        result["links"],
        key=lambda x: (
            -float(x["display_confidence"]),
            str(x["source"]),
            str(x["target"]),
            str(x["relationship"]),
        ),
    )
    links_total = len(sorted_links)
    kept_links_raw = sorted_links[:100]
    links_omitted = max(0, links_total - len(kept_links_raw))
    top_links = kept_links_raw[:15]

    kept_links = [
        {
            "source": lnk["source"],
            "target": lnk["target"],
            "relationship": lnk["relationship"],
            "display_confidence": lnk["display_confidence"],
            "confidence_band": lnk["confidence_band"],
            "reason": lnk["reason"],
            "flags": list(lnk["flags"]),
            "evidence_ids": [str(e) for e in lnk["evidence_ids"][:8]],
        }
        for lnk in kept_links_raw
    ]

    # Collect all cited evidence IDs across retained sections
    cited_ev_ids: set[str] = set()
    for ind_evs in ind_ev_map.values():
        cited_ev_ids.update(ind_evs)
    for rel in original_relationships:
        cited_ev_ids.update(str(e) for e in rel["evidence_ids"])
    for lnk in kept_links:
        cited_ev_ids.update(str(e) for e in lnk["evidence_ids"])
    for ig in ignored_records:
        cited_ev_ids.update(str(e) for e in ig["evidence_ids"])

    rel_explanations: list[dict[str, object]] = []
    for lnk in top_links:
        src = str(lnk["source"])
        tgt = str(lnk["target"])
        ev_ids = [str(e) for e in lnk["evidence_ids"][:8]]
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
                "evidence_ids": ev_ids,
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

    # Timeline (sorted synthetic indicator observation milestones + cited evidence events)
    timeline: list[dict[str, object]] = []
    case_ind_ids = [seed_id] + [str(ind["id"]) for ind in result["indicators"]]
    for iid in case_ind_ids:
        ind_obj = engine.world.indicators_by_id[iid]
        evs = ind_ev_map.get(iid, [])[:5]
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
    timeline.sort(
        key=lambda item: (
            str(item["timestamp"]),
            str(item["event_kind"]),
            str(item["indicator_id"] or ""),
        )
    )

    # Who should act on what (High -> Annex A, Medium -> Annex B, Excluded -> shared/bridge)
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
                        "Shared infrastructure IP excluded so unrelated sites are not affected."
                        if itype == "ip"
                        else "Bridge-flagged fingerprint excluded because it joins unconnected groups."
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
                    "evidence_ids": evs[:6],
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
                    "evidence_ids": evs[:6],
                }
            )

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

    summary_by_recipient = _group_actions_by_recipient(recommended_actions, "Annex A")
    review_summary_by_recipient = _group_actions_by_recipient(
        review_before_acting, "Annex B", prefix="Probable (review before acting) — "
    )

    # Executive summary (4-6 natural prose sentences, <= 120 words, no raw link counts)
    total_found = len(result["indicators"])
    approx_phrase = (
        f"more than {(total_found // 10) * 10} likely related indicators"
        if total_found >= 20
        else _plural(total_found, "likely related indicator")
    )
    type_counts = Counter(str(ind["type"]) for ind in result["indicators"])

    rel_freq = Counter(str(rel["relationship"]) for rel in original_relationships)
    tie_list = [
        _TIE_PHRASES[r]
        for r, _ in rel_freq.most_common()
        if r in _TIE_PHRASES
    ][:3]
    tie_text = (
        ", ".join(tie_list[:-1]) + f", and {tie_list[-1]}"
        if len(tie_list) > 1
        else (tie_list[0] if tie_list else "shared infrastructure")
    )

    ignored_types: list[str] = []
    if any(ig["target_type"] == "ip" for ig in ignored_records):
        ignored_types.append("shared hosting")
    if any(ig["relationship"] == "uses_cert" for ig in ignored_records):
        ignored_types.append("a certificate used by many unrelated sites")
    if any(ig["relationship"] in {"similar_name", "same_registrar", "hosted_on_same_asn"} for ig in ignored_records):
        ignored_types.append("weak name clues")
    ignored_phrase = (
        ", ".join(ignored_types[:-1]) + f", and {ignored_types[-1]}"
        if len(ignored_types) > 1
        else (ignored_types[0] if ignored_types else "unverified signals")
    )

    # 3 numbered next steps with counts & Annex references (prefer distinct recipients)
    step_candidates: list[str] = []
    seen_recipients: set[str] = set()
    for row in summary_by_recipient:
        rec = str(row["recipient"])
        seen_recipients.add(rec)
        step_candidates.append(
            f"Ask {rec.lower()} to review {row['target_summary']} ({row['annex']})"
        )
    if len(step_candidates) < 3:
        for row in review_summary_by_recipient:
            rec = str(row["recipient"])
            if rec in seen_recipients:
                continue
            seen_recipients.add(rec)
            step_candidates.append(
                f"Ask {rec.lower()} to review {row['target_summary']} before acting ({row['annex']})"
            )
            if len(step_candidates) == 3:
                break
    if len(step_candidates) < 3:
        for row in review_summary_by_recipient:
            line = f"Ask {row['recipient'].lower()} to review {row['target_summary']} before acting ({row['annex']})"
            if line not in step_candidates:
                step_candidates.append(line)
                if len(step_candidates) == 3:
                    break
    next_steps_items = step_candidates[:3]
    if next_steps_items:
        next_steps_sentence = "Recommended next steps: " + "; ".join(
            f"({idx + 1}) {item[0].lower() + item[1:]}"
            for idx, item in enumerate(next_steps_items)
        ) + "."
    else:
        next_steps_sentence = "Recommended next step: review unverified leads in Annex B."

    summary_text = (
        f"Starting from {seed_info['value']}, this synthetic review identified {approx_phrase}. "
        f"These indicators are likely connected through {tie_text}, rather than coincidence. "
        f"We set aside {ignored_phrase} as unverified signals so unrelated sites are not affected. "
        f"Overall, {len(verified_high)} indicators are High confidence, {len(probable_medium)} are Medium confidence needing review, and {len(low_hypotheses)} remain unverified leads. "
        f"{next_steps_sentence}"
    )
    words = summary_text.split()
    if len(words) > 120:
        summary_text = " ".join(words[:118]).rstrip(".,;:") + "."

    strongest_evs = [str(e) for e in top_links[0]["evidence_ids"]] if top_links else []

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
                "Shared hosting IPs, wildcard certificates, bridge-flagged kits or tracking codes, and lookalike names are "
                "set aside so unrelated infrastructure is excluded from findings and actions."
            ),
            "evidence_ids": [
                eid for ig in ignored_records[:3] for eid in ig["evidence_ids"][:1]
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
            "confidence_band_counts": {
                "High": len(verified_high),
                "Medium": len(probable_medium),
                "Low": len(low_hypotheses),
                "Suppressed": len(ignored_records),
            },
            "next_steps": next_steps_items,
            "strongest_link_evidence_ids": strongest_evs,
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
                "id": ind["id"],
                "type": ind["type"],
                "value": ind["value"],
                "hop": ind["hop"],
                "display_confidence": ind["display_confidence"],
                "confidence_band": ind["confidence_band"],
                "display_path": format_display_path([str(p) for p in ind["path"]], engine),
                "evidence_ids": ind_ev_map.get(str(ind["id"]), [])[:8],
            }
            for ind in result["indicators"]
        ],
        "original_relationships": original_relationships,
        "links": kept_links,
        "links_total": links_total,
        "links_omitted": links_omitted,
        "relationship_explanations": rel_explanations,
        "evidence": evidence_list,
        "timeline": timeline,
        "who_should_act": {
            "summary_by_recipient": summary_by_recipient,
            "review_summary_by_recipient": review_summary_by_recipient,
            "recommended_actions": recommended_actions,
            "review_before_acting": review_before_acting,
            "excluded_from_action": excluded_from_action,
        },
        "actions": summary_by_recipient,
        "limitations": limitations,
    }
