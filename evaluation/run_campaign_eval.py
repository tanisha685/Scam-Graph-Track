#!/usr/bin/env python3
"""Offline B-cubed campaign recovery evaluation against evaluation/answer_key.json."""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.engine.campaign_detector import detect_campaigns  # noqa: E402
from backend.engine.pivot_engine import PivotEngine  # noqa: E402


def compute_bcubed(
    truth_labels: dict[str, str],
    pred_labels: dict[str, str],
) -> dict[str, float]:
    """Compute B-cubed precision, recall, and F1 over the shared key universe."""
    items = sorted(truth_labels.keys())
    if not items:
        return {"precision": 1.0, "recall": 1.0, "f1": 1.0}
    if set(pred_labels.keys()) != set(items):
        raise ValueError("truth_labels and pred_labels must cover identical item keys.")

    truth_groups: dict[str, set[str]] = defaultdict(set)
    pred_groups: dict[str, set[str]] = defaultdict(set)
    for item in items:
        truth_groups[truth_labels[item]].add(item)
        pred_groups[pred_labels[item]].add(item)

    prec_sum = 0.0
    rec_sum = 0.0
    for item in items:
        t_set = truth_groups[truth_labels[item]]
        p_set = pred_groups[pred_labels[item]]
        overlap = len(t_set & p_set)
        prec_sum += overlap / len(p_set)
        rec_sum += overlap / len(t_set)

    precision = prec_sum / len(items)
    recall = rec_sum / len(items)
    f1 = (2.0 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    return {
        "precision": round(precision, 6),
        "recall": round(recall, 6),
        "f1": round(f1, 6),
    }


def evaluate_campaigns(
    root: Path = ROOT,
    world_dir: Path | None = None,
    answer_key_path: Path | None = None,
) -> dict[str, object]:
    """Run campaign recovery and compute B-cubed scores + per-campaign diagnostics."""
    resolved_world = world_dir if world_dir is not None else (root / "world")
    resolved_ak = (
        answer_key_path
        if answer_key_path is not None
        else (root / "evaluation" / "answer_key.json")
    )
    answer_key = json.loads(resolved_ak.read_text(encoding="utf-8"))
    campaigns_gt = answer_key["campaigns"]

    eng = PivotEngine(resolved_world)
    detected = detect_campaigns(eng)
    pred_campaigns = detected["campaigns"]
    diagnostics = detected["diagnostics"]

    truth_camp_only: dict[str, str] = {}
    for ckey, cdata in campaigns_gt.items():
        for iid in cdata["indicator_ids"]:
            truth_camp_only[iid] = ckey

    pred_by_ind: dict[str, str] = {}
    for pc in pred_campaigns:
        cid = str(pc["campaign_id"])
        for iid in pc["indicator_ids"]:
            pred_by_ind[str(iid)] = cid

    # View (a): campaign indicators only
    pred_camp_only = {
        iid: pred_by_ind.get(iid, f"__singleton_{iid}") for iid in truth_camp_only
    }
    scores_campaign_only = compute_bcubed(truth_camp_only, pred_camp_only)

    # View (b): all indicators including benign/decoy (benign unclustered = singleton)
    all_ids = sorted(eng.world.indicators_by_id.keys())
    truth_all = {
        iid: truth_camp_only.get(iid, f"__benign_singleton_{iid}") for iid in all_ids
    }
    pred_all = {
        iid: pred_by_ind.get(iid, f"__pred_singleton_{iid}") for iid in all_ids
    }
    scores_all = compute_bcubed(truth_all, pred_all)

    # Per-campaign diagnostics
    per_campaign: list[dict[str, object]] = []
    matched_pred_cids: set[str] = set()
    pred_map = {str(pc["campaign_id"]): set(pc["indicator_ids"]) for pc in pred_campaigns}

    for ckey, cdata in campaigns_gt.items():
        gt_set = set(cdata["indicator_ids"])
        # Match to the predicted cluster with largest intersection
        best_cid = None
        best_overlap = 0
        for cid, pset in pred_map.items():
            ov = len(gt_set & pset)
            if ov > best_overlap:
                best_overlap = ov
                best_cid = cid

        if best_cid is not None:
            matched_pred_cids.add(best_cid)
            pset = pred_map[best_cid]
        else:
            pset = set()

        missed = sorted(gt_set - pset)
        wrongly_pulled = sorted(pset - gt_set)
        missed_details = [
            {
                "id": iid,
                "type": eng.world.indicators_by_id[iid]["type"],
                "value": eng.world.indicators_by_id[iid]["value"],
                "why": diagnostics.get(iid, f"assigned to {pred_by_ind.get(iid, 'other')}"),
            }
            for iid in missed
        ]
        extra_details = [
            {
                "id": iid,
                "type": eng.world.indicators_by_id[iid]["type"],
                "value": eng.world.indicators_by_id[iid]["value"],
                "true_owner": truth_camp_only.get(iid, "benign/decoy"),
            }
            for iid in wrongly_pulled
        ]
        per_campaign.append(
            {
                "ground_truth_campaign": ckey,
                "ground_truth_name": cdata["name"],
                "matched_cluster": best_cid,
                "ground_truth_size": len(gt_set),
                "recovered_count": best_overlap,
                "predicted_cluster_size": len(pset),
                "missed_indicators": missed_details,
                "wrongly_pulled_indicators": extra_details,
            }
        )

    spurious_clusters = [
        {
            "campaign_id": pc["campaign_id"],
            "size": pc["size"],
            "counts_by_type": pc["counts_by_type"],
            "sample_members": pc["indicator_ids"][:6],
            "profile": pc["profile"],
        }
        for pc in pred_campaigns
        if pc["campaign_id"] not in matched_pred_cids
    ]

    return {
        "view_a_campaign_only": {
            "indicator_count": len(truth_camp_only),
            **scores_campaign_only,
        },
        "view_b_all_indicators": {
            "indicator_count": len(all_ids),
            **scores_all,
        },
        "detected_cluster_count": len(pred_campaigns),
        "ground_truth_campaign_count": len(campaigns_gt),
        "per_campaign": per_campaign,
        "spurious_clusters": spurious_clusters,
    }


def render_markdown(report: dict[str, object]) -> str:
    va = report["view_a_campaign_only"]
    vb = report["view_b_all_indicators"]
    lines = [
        "# ScamScope Campaign Recovery Evaluation (B-cubed)",
        "",
        "## Summary Scores",
        "",
        "| View | Indicators | B-cubed Precision | B-cubed Recall | B-cubed F1 |",
        "| --- | ---: | ---: | ---: | ---: |",
        f"| (a) Campaign indicators only | {va['indicator_count']} | {va['precision']:.4f} | {va['recall']:.4f} | {va['f1']:.4f} |",
        f"| (b) All indicators (benign = singleton) | {vb['indicator_count']} | {vb['precision']:.4f} | {vb['recall']:.4f} | {vb['f1']:.4f} |",
        "",
        f"Detected clusters: **{report['detected_cluster_count']}** (Ground truth: **{report['ground_truth_campaign_count']}**)",
        "",
        "## Per-Campaign Recovery",
        "",
    ]
    for pc in report["per_campaign"]:
        lines.append(
            f"### {pc['ground_truth_campaign']} ({pc['ground_truth_name']}) -> {pc['matched_cluster'] or 'UNMATCHED'}"
        )
        lines.append(
            f"- Recovered: **{pc['recovered_count']} / {pc['ground_truth_size']}** "
            f"(predicted cluster size: {pc['predicted_cluster_size']})"
        )
        if pc["missed_indicators"]:
            lines.append("- Missed scam indicators:")
            for m in pc["missed_indicators"]:
                lines.append(f"  - `{m['id']}` ({m['type']}: `{m['value']}`) — {m['why']}")
        else:
            lines.append("- Missed scam indicators: None")
        if pc["wrongly_pulled_indicators"]:
            lines.append("- Wrongly pulled in:")
            for w in pc["wrongly_pulled_indicators"]:
                lines.append(f"  - `{w['id']}` ({w['type']}: `{w['value']}`, owner={w['true_owner']})")
        else:
            lines.append("- Wrongly pulled in: None")
        lines.append("")

    if report["spurious_clusters"]:
        lines.append("## Extra (Non-Campaign) Predicted Clusters")
        lines.append("")
        for sc in report["spurious_clusters"]:
            lines.append(
                f"- **{sc['campaign_id']}** (size {sc['size']}, types={sc['counts_by_type']}): "
                f"sample={sc['sample_members']} — {sc['profile']}"
            )
    else:
        lines.append("## Extra (Non-Campaign) Predicted Clusters\n\nNone.")

    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate ScamScope campaign recovery (B-cubed).")
    parser.add_argument(
        "--world-dir",
        type=Path,
        default=None,
        help="Path to world directory (default: <repo>/world)",
    )
    parser.add_argument(
        "--answer-key",
        type=Path,
        default=None,
        help="Path to answer_key.json (default: <repo>/evaluation/answer_key.json)",
    )
    args = parser.parse_args()

    report = evaluate_campaigns(
        ROOT,
        world_dir=args.world_dir,
        answer_key_path=args.answer_key,
    )

    using_defaults = args.world_dir is None and args.answer_key is None
    if using_defaults:
        results_dir = ROOT / "evaluation" / "results"
        results_dir.mkdir(parents=True, exist_ok=True)
        (results_dir / "campaign_eval.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
        (results_dir / "campaign_eval.md").write_text(
            render_markdown(report), encoding="utf-8"
        )

    va = report["view_a_campaign_only"]
    vb = report["view_b_all_indicators"]
    print("=== ScamScope Campaign Recovery (B-cubed) ===")
    print(
        f"View (a) Campaign only ({va['indicator_count']}): "
        f"P={va['precision']:.4f}  R={va['recall']:.4f}  F1={va['f1']:.4f}"
    )
    print(
        f"View (b) All indicators ({vb['indicator_count']}): "
        f"P={vb['precision']:.4f}  R={vb['recall']:.4f}  F1={vb['f1']:.4f}"
    )
    print(
        f"Detected clusters: {report['detected_cluster_count']} "
        f"(ground truth: {report['ground_truth_campaign_count']})"
    )
    print("\nPer-campaign breakdown:")
    for pc in report["per_campaign"]:
        print(
            f"  {pc['ground_truth_campaign']:<6} -> {str(pc['matched_cluster']):<4} "
            f"recovered={pc['recovered_count']}/{pc['ground_truth_size']} "
            f"missed={len(pc['missed_indicators'])} "
            f"wrong_pulled={len(pc['wrongly_pulled_indicators'])}"
        )
        for m in pc["missed_indicators"]:
            print(f"    MISSED {m['id']} ({m['type']} {m['value']}): {m['why']}")
        for w in pc["wrongly_pulled_indicators"]:
            print(f"    EXTRA  {w['id']} ({w['type']} {w['value']}) [true={w['true_owner']}]")

    if report["spurious_clusters"]:
        print("\nExtra non-campaign clusters:")
        for sc in report["spurious_clusters"]:
            print(
                f"  {sc['campaign_id']}: size={sc['size']} counts={sc['counts_by_type']} "
                f"sample={sc['sample_members'][:4]}"
            )

    if using_defaults:
        print("\nWrote evaluation/results/campaign_eval.json and campaign_eval.md")
    return 0 if (va["f1"] >= 0.95 and vb["f1"] >= 0.95) else 1


if __name__ == "__main__":
    sys.exit(main())
