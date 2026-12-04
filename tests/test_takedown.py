"""Unit tests for deterministic synthetic takedown draft generation."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.engine.pivot_engine import PivotEngine
from backend.reports.case_builder import build_case
from backend.reports.takedown_drafts import build_takedown_drafts


FORBIDDEN_WORDS = ("fraud", "criminal", "guilty")


class TestTakedownDrafts(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = PivotEngine(ROOT / "world")
        cls.case = build_case(cls.engine, "traffic-check-01.example")

    def test_draft_format_and_forbidden_words(self) -> None:
        drafts = build_takedown_drafts(self.case)
        self.assertEqual(len(drafts), 3)
        for draft in drafts:
            self.assertEqual(draft["status"], "DRAFT")
            self.assertTrue(draft["body"].startswith("DRAFT, for investigator review. Not sent."))
            combined = " ".join(
                str(draft[field])
                for field in ("recipient_type", "address", "subject", "body")
            ).lower()
            for word in FORBIDDEN_WORDS:
                self.assertNotIn(word, combined)

    def test_only_case_indicators_and_evidence_ids_are_used(self) -> None:
        case_indicator_values = {
            str(row["value"])
            for row in self.case["indicators"]
            if isinstance(row, dict)
        }
        seed_value = str(self.case["header"]["seed"]["value"])
        case_indicator_values.add(seed_value)
        case_evidence_ids = {
            str(row["id"])
            for row in self.case["evidence"]
            if isinstance(row, dict)
        }

        for draft in build_takedown_drafts(self.case):
            for indicator in draft["indicators"]:
                self.assertIn(indicator, case_indicator_values)
            for evidence_id in draft["evidence_ids"]:
                self.assertIn(evidence_id, case_evidence_ids)

    def test_shared_infrastructure_is_not_targeted(self) -> None:
        case = build_case(self.engine, "traffic-check-01.example")
        shared_ip_ids = {
            iid
            for iid, ind in self.engine.world.indicators_by_id.items()
            if ind["type"] == "ip"
            and len(self.engine.world.fingerprint_domains.get(iid, set())) >= 25
        }
        cert_nodes = [
            (len(self.engine.world.fingerprint_domains.get(iid, set())), iid)
            for iid, ind in self.engine.world.indicators_by_id.items()
            if ind["type"] == "cert_fingerprint"
        ]
        wildcard_cert_id = max(cert_nodes)[1]

        case_indicators = {
            str(row["id"]): str(row["value"])
            for row in case["indicators"]
        }
        forbidden_values = {
            case_indicators[iid]
            for iid in shared_ip_ids | {wildcard_cert_id}
            if iid in case_indicators
        }
        for draft in build_takedown_drafts(case):
            for value in draft["indicators"]:
                self.assertNotIn(value, forbidden_values)

    def test_determinism_across_two_runs(self) -> None:
        first = build_takedown_drafts(build_case(self.engine, "trafficdues@examplebank"))
        second = build_takedown_drafts(build_case(self.engine, "trafficdues@examplebank"))
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main(verbosity=2)
