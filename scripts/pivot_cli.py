#!/usr/bin/env python3
"""CLI entrypoint for the ScamScope pivot engine."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.engine import config  # noqa: E402
from backend.engine.pivot_engine import PivotEngine  # noqa: E402


def format_text_report(result: dict[str, object]) -> str:
    seed = result["seed"]
    params = result["params"]
    indicators = result["indicators"]
    links = result["links"]
    suppressed = result["suppressed_links"]

    lines = [
        f"Seed       : {seed['value']} ({seed['id']}, {seed['type']})",
        f"Params     : depth={params['depth']}, min_conf={params['min_conf']}",
        f"Runtime    : {result['runtime_ms']} ms",
        f"Indicators : {len(indicators)} discovered",
        f"Links      : {len(links)} active, {len(suppressed)} suppressed",
        "",
        "Discovered Indicators:",
    ]
    for ind in indicators[:25]:
        path_str = " -> ".join(ind["path"])
        lines.append(
            f"  [{ind['display_confidence']:.3f} {ind['confidence_band']}] hop={ind['hop']} {ind['id']} "
            f"({ind['type']}: {ind['value']}) | path: {path_str}"
        )
    if len(indicators) > 25:
        lines.append(f"  ... ({len(indicators) - 25} more indicators)")

    lines.append("")
    lines.append("Sample Active Links:")
    for lnk in sorted(links, key=lambda x: (-float(x["display_confidence"]), str(x["source"])))[:15]:
        flag_str = f" flags={lnk['flags']}" if lnk["flags"] else ""
        ignored = lnk.get("ignored_signals", [])
        ignored_str = f" ignored={len(ignored)}" if ignored else ""
        lines.append(
            f"  [{lnk['display_confidence']:.3f} {lnk['confidence_band']}] {lnk['source']} --{lnk['relationship']}--> "
            f"{lnk['target']} (ev={len(lnk['evidence_ids'])}{ignored_str}){flag_str}"
        )
        lines.append(f"          {lnk['reason']}")

    if suppressed:
        lines.append("")
        lines.append(f"Suppressed Links (showing up to 10 of {len(suppressed)}):")
        for sl in suppressed[:10]:
            lines.append(f"  {sl['source']} --{sl['relationship']}--> {sl['target']}: {sl['reason']}")

    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run ScamScope pivot traversal from a seed indicator.")
    parser.add_argument("seed", help="Indicator value or ID (e.g. dom_0001 or traffic-check-01.example)")
    parser.add_argument("--depth", type=int, default=config.DEFAULT_DEPTH, help="Max traversal depth (default: 4)")
    parser.add_argument(
        "--min-conf",
        type=float,
        default=config.DEFAULT_MIN_CONF,
        help="Minimum path confidence threshold (default: 0.35)",
    )
    parser.add_argument("--json", action="store_true", help="Output raw JSON result")
    args = parser.parse_args()

    engine = PivotEngine()
    try:
        result = engine.pivot(args.seed, depth=args.depth, min_conf=args.min_conf)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(format_text_report(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
