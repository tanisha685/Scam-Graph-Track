#!/usr/bin/env python3
"""Offline evaluation runner scoring the pivot engine against evaluation/answer_key.json."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.engine.pivot_engine import PivotEngine  # noqa: E402


def main() -> int:
    answer_key = json.loads((ROOT / "evaluation" / "answer_key.json").read_text(encoding="utf-8"))
    campaigns = answer_key["campaigns"]
    test_seeds = answer_key["test_seeds"]

    ind_to_camp: dict[str, str] = {}
    camp_sets: dict[str, set[str]] = {}
    for ckey, cdata in campaigns.items():
        cset = set(cdata["indicator_ids"])
        camp_sets[ckey] = cset
        for iid in cset:
            ind_to_camp[iid] = ckey

    engine = PivotEngine(ROOT / "world")

    header = (
        f"{'Status':<6} {'Camp':<6} {'Seed':<30} {'Ret':>4} "
        f"{'Recall':>10} {'ExclHits':>8} {'Precision':>10} {'ms':>7}"
    )
    print(header)
    print("-" * len(header))

    total_passed = 0
    total_inc = 0
    total_inc_hit = 0
    total_excl_hits = 0
    total_ret = 0
    total_tp = 0
    failure_details: list[str] = []

    for ts in test_seeds:
        seed_val = ts["seed_value"]
        must_include = ts["must_include"]
        must_exclude = ts["must_exclude"]

        seed_id = engine.world.resolve_seed(seed_val)["id"]
        expected_camp = ind_to_camp[seed_id]
        expected_set = camp_sets[expected_camp]

        result = engine.pivot(seed_val)
        returned_ids = {item["id"] for item in result["indicators"]}

        inc_hits = [iid for iid in must_include if iid in returned_ids]
        inc_missed = [iid for iid in must_include if iid not in returned_ids]
        excl_hits = [iid for iid in must_exclude if iid in returned_ids]
        tp_count = sum(1 for iid in returned_ids if iid in expected_set)
        non_camp = sorted(iid for iid in returned_ids if iid not in expected_set)

        recall = len(inc_hits) / len(must_include) if must_include else 1.0
        precision = tp_count / len(returned_ids) if returned_ids else 0.0
        passed = (len(inc_missed) == 0) and (len(excl_hits) == 0) and (precision == 1.0)

        if passed:
            total_passed += 1
        else:
            reasons = []
            if inc_missed:
                reasons.append(f"missed must_include={inc_missed}")
            if excl_hits:
                reasons.append(f"hit must_exclude={excl_hits}")
            if non_camp:
                reasons.append(f"non-campaign returned={non_camp[:8]}")
            failure_details.append(f"  {seed_val} ({expected_camp}): {'; '.join(reasons)}")

        total_inc += len(must_include)
        total_inc_hit += len(inc_hits)
        total_excl_hits += len(excl_hits)
        total_ret += len(returned_ids)
        total_tp += tp_count

        status = "PASS" if passed else "FAIL"
        recall_str = f"{len(inc_hits)}/{len(must_include)}"
        prec_str = f"{tp_count}/{len(returned_ids)} ({precision*100:.0f}%)"
        print(
            f"{status:<6} {expected_camp:<6} {seed_val:<30} {len(returned_ids):>4} "
            f"{recall_str:>10} {len(excl_hits):>8} {prec_str:>10} {result['runtime_ms']:>7.2f}"
        )

    print("-" * len(header))
    overall_recall = (total_inc_hit / total_inc * 100.0) if total_inc else 100.0
    overall_prec = (total_tp / total_ret * 100.0) if total_ret else 0.0
    print(
        f"Totals: {total_passed}/{len(test_seeds)} seeds passed | "
        f"must_include recall={total_inc_hit}/{total_inc} ({overall_recall:.1f}%) | "
        f"must_exclude hits={total_excl_hits} | "
        f"campaign precision={total_tp}/{total_ret} ({overall_prec:.1f}%)"
    )

    if failure_details:
        print("\nFailure details:")
        for line in failure_details:
            print(line)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
