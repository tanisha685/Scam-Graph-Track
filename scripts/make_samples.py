#!/usr/bin/env python3
"""Generate JSON and PDF sample case files for 3 seed types into samples/."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.engine.pivot_engine import PivotEngine  # noqa: E402
from backend.reports.case_builder import build_case  # noqa: E402
from backend.reports.json_exporter import export_case_json  # noqa: E402
from backend.reports.pdf_generator import export_case_pdf  # noqa: E402


def main() -> None:
    engine = PivotEngine(ROOT / "world")
    samples_dir = ROOT / "samples"
    samples_dir.mkdir(parents=True, exist_ok=True)

    # Pick 3 representative seeds (one domain, one UPI, one phone) from world/
    domain_seed = "traffic-check-01.example"
    upi_seed = "trafficdues@examplebank"
    phone_seed = next(
        ind["value"]
        for iid, ind in sorted(engine.world.indicators_by_id.items())
        if ind["type"] == "phone" and len(engine.world.fingerprint_domains.get(iid, set())) >= 10
    )

    specs = [
        ("domain_case", domain_seed),
        ("upi_case", upi_seed),
        ("phone_case", phone_seed),
    ]

    for slug, seed_val in specs:
        case = build_case(engine, seed_val)
        json_bytes = export_case_json(case)
        pdf_bytes = export_case_pdf(case)

        json_path = samples_dir / f"{slug}.json"
        pdf_path = samples_dir / f"{slug}.pdf"
        json_path.write_bytes(json_bytes)
        pdf_path.write_bytes(pdf_bytes)
        print(
            f"Wrote {json_path.relative_to(ROOT)} ({len(json_bytes)} bytes) and "
            f"{pdf_path.relative_to(ROOT)} ({len(pdf_bytes)} bytes) for seed={seed_val} "
            f"[case_id={case['header']['case_id']}]"
        )


if __name__ == "__main__":
    main()
