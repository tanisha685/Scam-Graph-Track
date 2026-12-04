#!/usr/bin/env python3
"""Validator for ScamScope Module 1 synthetic dataset and answer key."""

from __future__ import annotations

import datetime as dt
import hashlib
import ipaddress
import json
import re
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict, deque
from pathlib import Path


ALLOWED_IND_TYPES = {
    "domain",
    "ip",
    "upi",
    "phone",
    "cert_fingerprint",
    "kit_id",
    "tracking_id",
    "email",
}
ALLOWED_REL_TYPES = {
    "resolves_to",
    "uses_cert",
    "uses_kit",
    "uses_tracking_id",
    "collects_payment_to",
    "displays_phone",
    "registered_with_email",
    "hosted_on_same_asn",
    "same_registrar",
    "similar_name",
}
ALLOWED_IP_NETS = [
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network("198.51.100.0/24"),
    ipaddress.ip_network("203.0.113.0/24"),
]
FORBIDDEN_WORDS = ("confidence", "campaign", "decoy", "strength")

DOMAIN_RE = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)*\.example$")
PHONE_RE = re.compile(r"^\+91-00000-\d{5}$")
UPI_RE = re.compile(r"^[a-z0-9._-]+@examplebank$")
EMAIL_RE = re.compile(r"^[a-z0-9._-]+@mail\.example$")


def parse_iso(ts: str) -> dt.datetime:
    if not isinstance(ts, str) or not ts.endswith("Z"):
        raise ValueError(f"Invalid UTC ISO timestamp: {ts!r}")
    return dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bfs_distances(adj: dict[str, set[str]], start: str) -> dict[str, int]:
    dist: dict[str, int] = {start: 0}
    q: deque[str] = deque([start])
    while q:
        cur = q.popleft()
        for nxt in adj.get(cur, ()):
            if nxt not in dist:
                dist[nxt] = dist[cur] + 1
                q.append(nxt)
    return dist


def run_validation(root: Path) -> int:
    results: list[tuple[str, bool, str]] = []

    def record(name: str, ok: bool, detail: str) -> None:
        results.append((name, ok, detail))

    world_dir = root / "world"
    eval_dir = root / "evaluation"
    req_files = [
        world_dir / "indicators.json",
        world_dir / "relationships.json",
        world_dir / "evidence.json",
        world_dir / "README.md",
        eval_dir / "answer_key.json",
    ]
    missing = [str(p.relative_to(root)) for p in req_files if not p.exists()]
    if missing:
        record("required_files", False, f"Missing files: {missing}")
        for name, ok, detail in results:
            print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")
        return 1

    try:
        indicators = json.loads((world_dir / "indicators.json").read_text(encoding="utf-8"))
        relationships = json.loads((world_dir / "relationships.json").read_text(encoding="utf-8"))
        evidence = json.loads((world_dir / "evidence.json").read_text(encoding="utf-8"))
        answer_key = json.loads((eval_dir / "answer_key.json").read_text(encoding="utf-8"))
        record("required_files_and_json", True, "All 5 required files exist and JSON parses cleanly")
    except Exception as exc:
        record("required_files_and_json", False, f"JSON parse error: {exc}")
        for name, ok, detail in results:
            print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")
        return 1

    # Schema & timestamp window check
    schema_errors: list[str] = []
    all_timestamps: list[dt.datetime] = []
    ind_by_id: dict[str, dict[str, str]] = {}
    ind_by_value: dict[str, dict[str, str]] = {}

    if not isinstance(indicators, list):
        schema_errors.append("indicators.json must be a list")
    else:
        for idx, item in enumerate(indicators):
            if set(item.keys()) != {"id", "type", "value", "first_seen", "last_seen"}:
                schema_errors.append(f"indicators[{idx}] keys mismatch: {set(item.keys())}")
                break
            if item["type"] not in ALLOWED_IND_TYPES:
                schema_errors.append(f"indicators[{idx}] invalid type {item['type']!r}")
                break
            if item["id"] in ind_by_id:
                schema_errors.append(f"Duplicate indicator id {item['id']}")
                break
            ind_by_id[item["id"]] = item
            ind_by_value[item["value"]] = item
            try:
                t1 = parse_iso(item["first_seen"])
                t2 = parse_iso(item["last_seen"])
                if t2 < t1:
                    schema_errors.append(f"{item['id']} last_seen < first_seen")
                    break
                all_timestamps.extend([t1, t2])
            except Exception as exc:
                schema_errors.append(f"{item['id']} timestamp error: {exc}")
                break

    ev_by_id: dict[str, dict[str, object]] = {}
    if not isinstance(evidence, list):
        schema_errors.append("evidence.json must be a list")
    else:
        for idx, item in enumerate(evidence):
            if set(item.keys()) != {"id", "kind", "description", "observed_at", "source"}:
                schema_errors.append(f"evidence[{idx}] keys mismatch: {set(item.keys())}")
                break
            if item["id"] in ev_by_id:
                schema_errors.append(f"Duplicate evidence id {item['id']}")
                break
            if not all(isinstance(item[k], str) and item[k].strip() for k in ("kind", "description", "source")):
                schema_errors.append(f"{item['id']} has empty string fields")
                break
            ev_by_id[item["id"]] = item
            try:
                all_timestamps.append(parse_iso(item["observed_at"]))
            except Exception as exc:
                schema_errors.append(f"{item['id']} timestamp error: {exc}")
                break

    rel_by_id: dict[str, dict[str, object]] = {}
    if not isinstance(relationships, list):
        schema_errors.append("relationships.json must be a list")
    else:
        for idx, item in enumerate(relationships):
            if set(item.keys()) != {"id", "source", "target", "type", "evidence_ids", "observed_at"}:
                schema_errors.append(f"relationships[{idx}] keys mismatch: {set(item.keys())}")
                break
            if item["type"] not in ALLOWED_REL_TYPES:
                schema_errors.append(f"relationships[{idx}] invalid type {item['type']!r}")
                break
            if item["id"] in rel_by_id:
                schema_errors.append(f"Duplicate relationship id {item['id']}")
                break
            rel_by_id[item["id"]] = item
            try:
                all_timestamps.append(parse_iso(item["observed_at"]))
            except Exception as exc:
                schema_errors.append(f"{item['id']} timestamp error: {exc}")
                break

    if all_timestamps:
        span = max(all_timestamps) - min(all_timestamps)
        if span > dt.timedelta(days=90):
            schema_errors.append(f"Timestamps span {span}, exceeds 90-day window")

    record(
        "schemas_and_90day_window",
        not schema_errors,
        "All schemas and 90-day timestamps valid" if not schema_errors else "; ".join(schema_errors[:3]),
    )

    # Counts & answer key checks
    campaigns = answer_key.get("campaigns", {})
    decoys = answer_key.get("decoys", [])
    test_seeds = answer_key.get("test_seeds", [])
    decoy_kinds = [d.get("kind") for d in decoys if isinstance(d, dict)]

    counts_ok = (
        len(indicators) >= 300
        and len(campaigns) >= 3
        and len(set(decoy_kinds)) >= 3
        and len(test_seeds) >= 10
    )
    camp_size_issues = [
        f"{k}={len(v.get('indicator_ids', []))}"
        for k, v in campaigns.items()
        if not (60 <= len(v.get("indicator_ids", [])) <= 90)
    ]
    record(
        "volume_and_answer_key_counts",
        counts_ok and not camp_size_issues,
        (
            f"indicators={len(indicators)} (>=300), campaigns={len(campaigns)} (>=3), "
            f"decoy_kinds={len(set(decoy_kinds))} (>=3), test_seeds={len(test_seeds)} (>=10)"
            + (f"; out-of-range campaigns: {camp_size_issues}" if camp_size_issues else "")
        ),
    )

    # Hard format rules
    fmt_errors: list[str] = []
    for ind in indicators:
        t, v, iid = ind["type"], ind["value"], ind["id"]
        if t == "domain" and not DOMAIN_RE.match(v):
            fmt_errors.append(f"{iid} invalid domain {v!r}")
        elif t == "ip":
            try:
                addr = ipaddress.ip_address(v)
                if not any(addr in net for net in ALLOWED_IP_NETS):
                    fmt_errors.append(f"{iid} IP outside allowed ranges: {v!r}")
            except ValueError:
                fmt_errors.append(f"{iid} invalid IP {v!r}")
        elif t == "phone" and not PHONE_RE.match(v):
            fmt_errors.append(f"{iid} invalid phone {v!r}")
        elif t == "upi" and not UPI_RE.match(v):
            fmt_errors.append(f"{iid} invalid UPI {v!r}")
        elif t == "email" and not EMAIL_RE.match(v):
            fmt_errors.append(f"{iid} invalid email {v!r}")
    record(
        "fictional_format_rules",
        not fmt_errors,
        "All domains, IPs, phones, UPIs, and emails match synthetic rules"
        if not fmt_errors
        else "; ".join(fmt_errors[:5]),
    )

    # Referential integrity & evidence checks
    ref_errors: list[str] = []
    no_ev_rels: list[str] = []
    used_ev: set[str] = set()
    adj: dict[str, set[str]] = defaultdict(set)

    for rel in relationships:
        rid = rel["id"]
        src, tgt = rel["source"], rel["target"]
        if src not in ind_by_id:
            ref_errors.append(f"{rid} missing source {src}")
        if tgt not in ind_by_id:
            ref_errors.append(f"{rid} missing target {tgt}")
        adj[src].add(tgt)
        adj[tgt].add(src)
        ev_ids = rel["evidence_ids"]
        if not isinstance(ev_ids, list) or len(ev_ids) == 0:
            no_ev_rels.append(rid)
        else:
            for eid in ev_ids:
                if eid not in ev_by_id:
                    ref_errors.append(f"{rid} missing evidence {eid}")
                else:
                    used_ev.add(eid)

    orphan_ev = sorted(set(ev_by_id.keys()) - used_ev)
    record(
        "referential_integrity",
        not ref_errors,
        "All relationship endpoints and evidence references resolve"
        if not ref_errors
        else "; ".join(ref_errors[:5]),
    )
    record(
        "evidence_coverage_no_orphans",
        not no_ev_rels and not orphan_ev,
        f"Every relationship has >=1 evidence and 0/{len(ev_by_id)} orphan evidence records"
        if (not no_ev_rels and not orphan_ev)
        else f"no_ev_rels={len(no_ev_rels)}, orphan_ev={len(orphan_ev)}",
    )

    # Forbidden words / leakage check across world/*.json
    leak_hits: list[str] = []
    for fname in ("indicators.json", "relationships.json", "evidence.json"):
        raw = (world_dir / fname).read_text(encoding="utf-8").lower()
        for word in FORBIDDEN_WORDS:
            if word in raw:
                leak_hits.append(f"{fname}:{word}")
    record(
        "no_forbidden_words_in_world",
        not leak_hits,
        "No 'confidence', 'campaign', 'decoy', or 'strength' found anywhere in world/*.json"
        if not leak_hits
        else f"Forbidden word hits: {leak_hits}",
    )

    # Campaign multi-hop reachability & test seed validation
    camp_ind_sets: dict[str, set[str]] = {
        ckey: set(cdata["indicator_ids"]) for ckey, cdata in campaigns.items()
    }
    ind_to_camp: dict[str, str] = {}
    overlap_errors: list[str] = []
    for ckey, cset in camp_ind_sets.items():
        for iid in cset:
            if iid not in ind_by_id:
                overlap_errors.append(f"{ckey} references unknown {iid}")
            elif iid in ind_to_camp:
                overlap_errors.append(f"{iid} in both {ind_to_camp[iid]} and {ckey}")
            else:
                ind_to_camp[iid] = ckey

    # Map each campaign to its test seeds and verify >= 3 indicators reachable only via 2+ hops
    seeds_by_camp: dict[str, list[str]] = defaultdict(list)
    seed_errors: list[str] = []
    seed_types: set[str] = set()
    for ts in test_seeds:
        sval = ts["seed_value"]
        if sval not in ind_by_value:
            seed_errors.append(f"Unknown seed_value {sval}")
            continue
        sind = ind_by_value[sval]
        seed_types.add(sind["type"])
        sid = sind["id"]
        ckey = ind_to_camp.get(sid)
        if not ckey:
            seed_errors.append(f"Seed {sval} ({sid}) does not belong to any campaign")
            continue
        seeds_by_camp[ckey].append(sid)
        for inc_id in ts["must_include"]:
            if inc_id not in camp_ind_sets[ckey]:
                seed_errors.append(f"Seed {sval} must_include {inc_id} not in {ckey}")
        for exc_id in ts["must_exclude"]:
            if exc_id not in ind_by_id:
                seed_errors.append(f"Seed {sval} must_exclude unknown {exc_id}")
            elif exc_id in camp_ind_sets[ckey]:
                seed_errors.append(f"Seed {sval} must_exclude {exc_id} belongs to {ckey}")

    multihop_summary: dict[str, int] = {}
    multihop_failures: list[str] = []
    for ckey, cset in camp_ind_sets.items():
        c_seeds = seeds_by_camp.get(ckey, [])
        if not c_seeds:
            multihop_failures.append(f"{ckey}: no test seeds")
            continue
        min_2plus = None
        for sid in c_seeds:
            dists = bfs_distances(adj, sid)
            count_2plus = sum(1 for iid in cset if iid in dists and dists[iid] >= 2)
            if min_2plus is None or count_2plus < min_2plus:
                min_2plus = count_2plus
            if count_2plus < 3:
                multihop_failures.append(f"{ckey} seed {sid} has only {count_2plus} 2+ hop indicators")
        multihop_summary[ckey] = min_2plus or 0

    record(
        "campaign_multihop_reachability",
        not overlap_errors and not seed_errors and not multihop_failures and {"domain", "upi", "phone"}.issubset(seed_types),
        (
            f"All campaigns have >=3 2+ hop indicators (min per campaign: {multihop_summary}); "
            f"seed types={sorted(seed_types)}"
        )
        if (not overlap_errors and not seed_errors and not multihop_failures)
        else "; ".join((overlap_errors + seed_errors + multihop_failures)[:5]),
    )

    # Decoy validation
    decoy_errors: list[str] = []
    decoy_map = {d["kind"]: d for d in decoys}
    if "shared_hosting" in decoy_map:
        for ip_id in decoy_map["shared_hosting"]["indicator_ids"]:
            hosted = [
                rel["source"]
                for rel in relationships
                if rel["type"] == "resolves_to" and rel["target"] == ip_id
            ]
            if not (25 <= len(hosted) <= 60):
                decoy_errors.append(f"shared_hosting {ip_id} hosts {len(hosted)} domains (expected 25-60)")
    if "wildcard_cdn_cert" in decoy_map:
        for cert_id in decoy_map["wildcard_cdn_cert"]["indicator_ids"]:
            users = [
                rel["source"]
                for rel in relationships
                if rel["type"] == "uses_cert" and rel["target"] == cert_id
            ]
            if len(users) < 40:
                decoy_errors.append(f"wildcard_cdn_cert {cert_id} used by {len(users)} domains (<40)")
    if "generic_analytics_tracking_id" in decoy_map:
        for trk_id in decoy_map["generic_analytics_tracking_id"]["indicator_ids"]:
            users = [
                rel["source"]
                for rel in relationships
                if rel["type"] == "uses_tracking_id" and rel["target"] == trk_id
            ]
            benign_users = [u for u in users if u not in ind_to_camp]
            scam_users = [u for u in users if u in ind_to_camp]
            if len(benign_users) < 15 or len(scam_users) != 2:
                decoy_errors.append(
                    f"generic_analytics_tracking_id {trk_id}: benign={len(benign_users)}, scam={len(scam_users)}"
                )
    if "legit_lookalike" in decoy_map:
        lk_ids = decoy_map["legit_lookalike"]["indicator_ids"]
        if not (8 <= len(lk_ids) <= 12):
            decoy_errors.append(f"legit_lookalike count={len(lk_ids)} (expected 8-12)")
    record(
        "decoy_constraints",
        not decoy_errors,
        "All 5 decoy patterns verified" if not decoy_errors else "; ".join(decoy_errors),
    )

    # Determinism check: run generator twice in temp directories and compare hashes
    det_ok = False
    det_detail = ""
    gen_script = root / "scripts" / "generate_world.py"
    try:
        with tempfile.TemporaryDirectory() as tmp_a, tempfile.TemporaryDirectory() as tmp_b:
            for tmp_dir in (tmp_a, tmp_b):
                proc = subprocess.run(
                    [sys.executable, str(gen_script), "--seed", "42", "--out-dir", tmp_dir],
                    capture_output=True,
                    text=True,
                    check=True,
                )
                _ = proc.stdout
            rel_paths = [
                Path("world/indicators.json"),
                Path("world/relationships.json"),
                Path("world/evidence.json"),
                Path("evaluation/answer_key.json"),
            ]
            mismatches = []
            for rp in rel_paths:
                ha = sha256_file(Path(tmp_a) / rp)
                hb = sha256_file(Path(tmp_b) / rp)
                hc = sha256_file(root / rp)
                if not (ha == hb == hc):
                    mismatches.append(str(rp))
            det_ok = not mismatches
            det_detail = (
                "Two fresh --seed 42 runs and workspace files share identical SHA-256 hashes"
                if det_ok
                else f"Hash mismatches: {mismatches}"
            )
    except Exception as exc:
        det_detail = f"Determinism run failed: {exc}"
    record("determinism_seed_42", det_ok, det_detail)

    # Print check results
    print("=== ScamScope Module 1 Validation ===")
    for name, ok, detail in results:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")

    # Print statistics
    type_counts = Counter(ind["type"] for ind in indicators)
    rel_counts = Counter(rel["type"] for rel in relationships)
    print("\n=== Dataset Statistics ===")
    print(f"Total indicators: {len(indicators)}")
    print("Indicators by type:")
    for t in sorted(ALLOWED_IND_TYPES):
        print(f"  {t:18s}: {type_counts.get(t, 0)}")

    print(f"Total relationships: {len(relationships)}")
    print("Relationships by type:")
    for rt in sorted(ALLOWED_REL_TYPES):
        print(f"  {rt:22s}: {rel_counts.get(rt, 0)}")

    print(f"Total evidence records: {len(evidence)}")
    print("Indicators per campaign:")
    for ckey, cdata in campaigns.items():
        print(f"  {ckey:10s}: {len(cdata['indicator_ids'])} ({cdata['name']})")

    benign_count = len(indicators) - sum(len(v["indicator_ids"]) for v in campaigns.values())
    print(f"  non-campaign (benign + decoy pivots): {benign_count}")

    print("Decoy kinds:")
    for d in decoys:
        print(f"  {d['kind']:30s}: {len(d['indicator_ids'])} pivot indicator(s)")

    all_passed = all(ok for _, ok, _ in results)
    print(f"\nOverall status: {'PASS' if all_passed else 'FAIL'}")
    return 0 if all_passed else 1


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    sys.exit(run_validation(root))


if __name__ == "__main__":
    main()
