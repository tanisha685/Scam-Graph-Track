#!/usr/bin/env python3
"""Unit tests for ScamScope deterministic JSON and PDF case-file generation."""

from __future__ import annotations

import base64
import json
import re
import sys
import time
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.engine.pivot_engine import PivotEngine  # noqa: E402
from backend.reports.case_builder import build_case  # noqa: E402
from backend.reports.json_exporter import export_case_json  # noqa: E402
from backend.reports.pdf_generator import export_case_pdf  # noqa: E402


FORBIDDEN_WORDS = ("fraudster", "fraud", "criminal", "guilty", "gang member")


def extract_pdf_text(pdf_bytes: bytes) -> str:
    """Decode ASCII85 + FlateDecode streams in a ReportLab PDF and extract text strings."""
    chunks: list[str] = []
    for match in re.finditer(rb"stream\r?\n(.*?)endstream", pdf_bytes, flags=re.DOTALL):
        raw_stream = match.group(1).strip()
        if raw_stream.endswith(b"~>"):
            try:
                raw_stream = zlib.decompress(base64.a85decode(raw_stream, adobe=True))
            except Exception:
                pass
        else:
            try:
                raw_stream = zlib.decompress(raw_stream)
            except zlib.error:
                pass
        text_stream = raw_stream.decode("latin-1", errors="ignore")
        for lit in re.findall(r"\(([^()]*)\)", text_stream):
            chunks.append(lit)
    return " ".join(chunks)


def count_pdf_pages(pdf_bytes: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page\b(?!s)", pdf_bytes))


class TestCaseFileReports(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = PivotEngine(ROOT / "world")
        cls.seed = "traffic-check-01.example"

    def test_casefile_json_valid_and_all_findings_have_evidence(self) -> None:
        t0 = time.perf_counter()
        case = build_case(self.engine, self.seed)
        raw_json = export_case_json(case)
        self.assertLess(time.perf_counter() - t0, 10.0)

        parsed = json.loads(raw_json.decode("utf-8"))
        self.assertEqual(parsed["schema_version"], "1.0.0")
        self.assertIn("All data in this report is synthetic.", parsed["header"]["notice"])
        self.assertLessEqual(parsed["executive_summary"]["word_count"], 150)

        for tier in ("verified_high", "probable_medium"):
            for item in parsed["findings"][tier]:
                self.assertGreater(len(item["evidence_ids"]), 0, f"Missing evidence on {item['id']}")
        for item in parsed["findings"]["weak_or_ignored"]["low_confidence_indicators"]:
            self.assertGreater(len(item["evidence_ids"]), 0)
        for ig in parsed["findings"]["weak_or_ignored"]["suppressed_signals"]:
            self.assertGreater(len(ig["evidence_ids"]), 0)
        for act in parsed["who_should_act"]["recommended_actions"]:
            self.assertGreater(len(act["evidence_ids"]), 0)
        for lim in parsed["limitations"]:
            self.assertGreater(len(lim["evidence_ids"]), 0)

    def test_pdf_starts_with_header_and_has_at_least_two_pages(self) -> None:
        t0 = time.perf_counter()
        case = build_case(self.engine, self.seed)
        pdf_bytes = export_case_pdf(case)
        self.assertLess(time.perf_counter() - t0, 10.0)

        self.assertTrue(pdf_bytes.startswith(b"%PDF"))
        self.assertGreaterEqual(count_pdf_pages(pdf_bytes), 2)
        text = extract_pdf_text(pdf_bytes)
        self.assertIn("ScamScope | EnfoldAI | synthetic data", text)
        self.assertIn("HIGH", text)

    def test_case_id_stable_across_two_runs(self) -> None:
        c1 = build_case(self.engine, "trafficdues@examplebank")
        c2 = build_case(self.engine, "trafficdues@examplebank")
        self.assertEqual(c1["header"]["case_id"], c2["header"]["case_id"])
        self.assertEqual(export_case_json(c1), export_case_json(c2))

    def test_forbidden_words_absent_from_json_and_pdf_text(self) -> None:
        for seed in ("traffic-check-01.example", "trafficdues@examplebank"):
            case = build_case(self.engine, seed)
            json_text = export_case_json(case).decode("utf-8").lower()
            pdf_text = extract_pdf_text(export_case_pdf(case)).lower()
            for word in FORBIDDEN_WORDS:
                self.assertNotIn(word, json_text, f"Forbidden word {word!r} in JSON for {seed}")
                self.assertNotIn(word, pdf_text, f"Forbidden word {word!r} in PDF for {seed}")

    def test_no_indicator_outside_engine_result_and_no_shared_hubs_in_actions(self) -> None:
        # Pick a domain sitting on both a shared-hosting IP and the wildcard CDN cert
        cert_nodes = sorted(
            (len(self.engine.world.fingerprint_domains.get(iid, set())), iid)
            for iid, ind in self.engine.world.indicators_by_id.items()
            if ind["type"] == "cert_fingerprint"
        )
        wildcard_cert = cert_nodes[-1][1]
        ip_nodes = sorted(
            (len(self.engine.world.fingerprint_domains.get(iid, set())), iid)
            for iid, ind in self.engine.world.indicators_by_id.items()
            if ind["type"] == "ip" and len(self.engine.world.fingerprint_domains.get(iid, set())) >= 25
        )
        shared_ips = {iid for _, iid in ip_nodes}

        # Pick a domain connected to wildcard_cert so wildcard_cert appears in suppressed signals
        seed_dom = sorted(self.engine.world.fingerprint_domains[wildcard_cert])[0]
        engine_res = self.engine.pivot(seed_dom)
        engine_ids = {ind["id"] for ind in engine_res["indicators"]}

        case = build_case(self.engine, seed_dom)
        case_ind_ids = {ind["id"] for ind in case["indicators"]}
        self.assertEqual(case_ind_ids, engine_ids)

        for tier in ("verified_high", "probable_medium"):
            for item in case["findings"][tier]:
                self.assertIn(item["id"], engine_ids)
        for item in case["findings"]["weak_or_ignored"]["low_confidence_indicators"]:
            self.assertIn(item["id"], engine_ids)

        action_ids = {act["indicator_id"] for act in case["who_should_act"]["recommended_actions"]}
        action_ids |= {act["indicator_id"] for act in case["who_should_act"]["review_before_acting"]}
        self.assertTrue(action_ids.issubset(engine_ids))
        self.assertNotIn(wildcard_cert, action_ids)
        self.assertEqual(action_ids & shared_ips, set())


if __name__ == "__main__":
    unittest.main(verbosity=2)
