#!/usr/bin/env python3
"""Unit tests for B-cubed scoring, campaign detection, and backend isolation guard."""

from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.engine.campaign_detector import ATTRIBUTION_TYPES, detect_campaigns  # noqa: E402
from backend.engine.pivot_engine import PivotEngine  # noqa: E402
from evaluation.run_campaign_eval import compute_bcubed  # noqa: E402


class TestBCubedAndCampaignDetector(unittest.TestCase):
    def test_bcubed_perfect_clustering(self) -> None:
        truth = {"a": "c1", "b": "c1", "c": "c2", "d": "c2"}
        pred = {"a": "x", "b": "x", "c": "y", "d": "y"}
        res = compute_bcubed(truth, pred)
        self.assertAlmostEqual(res["precision"], 1.0)
        self.assertAlmostEqual(res["recall"], 1.0)
        self.assertAlmostEqual(res["f1"], 1.0)

    def test_bcubed_all_in_one_cluster(self) -> None:
        truth = {"a": "c1", "b": "c1", "c": "c1", "d": "c2", "e": "c2", "f": "c2"}
        pred = {k: "one" for k in truth}
        res = compute_bcubed(truth, pred)
        self.assertAlmostEqual(res["precision"], 0.5)
        self.assertAlmostEqual(res["recall"], 1.0)
        self.assertAlmostEqual(res["f1"], 2.0 / 3.0, places=5)

    def test_bcubed_all_singletons(self) -> None:
        truth = {"a": "c1", "b": "c1", "c": "c1", "d": "c2", "e": "c2", "f": "c2"}
        pred = {k: f"s_{k}" for k in truth}
        res = compute_bcubed(truth, pred)
        self.assertAlmostEqual(res["precision"], 1.0)
        self.assertAlmostEqual(res["recall"], 1.0 / 3.0, places=5)
        self.assertAlmostEqual(res["f1"], 0.5, places=5)

    def test_detector_runtime_and_excludes_decoys_from_clustering_links(self) -> None:
        eng = PivotEngine(ROOT / "world")
        t0 = time.perf_counter()
        out = detect_campaigns(eng)
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 10.0)

        campaigns = out["campaigns"]
        self.assertGreaterEqual(len(campaigns), 1)
        for c in campaigns:
            self.assertRegex(c["campaign_id"], r"^C\d+$")
            self.assertEqual(c["size"], len(c["indicator_ids"]))
            self.assertLessEqual(c["first_seen"], c["last_seen"])
            prof_l = c["profile"].lower()
            for bad in ("fraud", "criminal", "guilty"):
                self.assertNotIn(bad, prof_l)

        # Verify no IP, cert_fingerprint, or bridge-flagged fingerprint was used to link domains
        for fp_id in out["clustering_fingerprint_ids"]:
            st = eng.scorer.fp_stats[fp_id]
            self.assertIn(st.fp_type, ATTRIBUTION_TYPES)
            self.assertFalse(st.is_bridge)
            self.assertNotIn(st.fp_type, {"ip", "cert_fingerprint"})

        # Shared-hosting IPs and wildcard cert must never appear in clustering or campaigns
        wildcard_cert = max(
            (len(eng.world.fingerprint_domains.get(iid, set())), iid)
            for iid, ind in eng.world.indicators_by_id.items()
            if ind["type"] == "cert_fingerprint"
        )[1]
        shared_ips = {
            iid
            for iid, ind in eng.world.indicators_by_id.items()
            if ind["type"] == "ip" and len(eng.world.fingerprint_domains.get(iid, set())) >= 25
        }
        all_clustered_ids = {iid for c in campaigns for iid in c["indicator_ids"]}
        self.assertNotIn(wildcard_cert, all_clustered_ids)
        self.assertEqual(shared_ips & all_clustered_ids, set())

    def test_backend_has_no_reference_to_evaluation_or_answer_key(self) -> None:
        backend_dir = ROOT / "backend"
        hits = []
        for path in backend_dir.rglob("*"):
            if path.is_file() and path.suffix in {".py", ".json", ".txt", ".md"}:
                txt = path.read_text(encoding="utf-8", errors="ignore").lower()
                for token in ("answer_key", "evaluation"):
                    if token in txt:
                        hits.append(f"{path.relative_to(ROOT)}:{token}")
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
