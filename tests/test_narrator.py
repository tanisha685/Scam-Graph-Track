#!/usr/bin/env python3
"""Unit tests for Investigation Replay and the deterministic narrator."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.ai.narrator import build_replay  # noqa: E402
from backend.main import create_app  # noqa: E402


FORBIDDEN_WORDS = ("fraudster", "fraud", "criminal", "guilty", "gang")


class TestNarratorReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._ctx = TestClient(create_app())
        cls.client = cls._ctx.__enter__()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._ctx.__exit__(None, None, None)

    def test_replay_deterministic_across_two_runs(self) -> None:
        payload = {"seed": "trafficdues@examplebank", "depth": 4, "min_conf": 0.35}
        r1 = self.client.post("/api/replay", json=payload)
        r2 = self.client.post("/api/replay", json=payload)
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r1.json(), r2.json())

        inv = self.client.post("/api/investigate", json=payload).json()
        self.assertEqual(build_replay(inv), build_replay(inv))

    def test_steps_reference_valid_ids_cover_nodes_once_and_clean_language(self) -> None:
        for seed in ("traffic-check-01.example", "trafficdues@examplebank", "+91-00000-41571"):
            payload = {"seed": seed, "depth": 4, "min_conf": 0.35}
            inv = self.client.post("/api/investigate", json=payload).json()
            rep = self.client.post("/api/replay", json=payload).json()

            steps = rep["steps"]
            self.assertGreaterEqual(len(steps), 4)
            self.assertEqual(steps[0]["title"], "Seed identified")
            self.assertEqual(steps[-2]["title"], "Clues set aside")
            self.assertEqual(steps[-1]["title"], "Summary")

            valid_nodes = {n["id"] for n in inv["graph"]["nodes"]}
            valid_edges = {e["id"] for e in inv["graph"]["edges"]}
            valid_supp = {se["id"] for se in inv["graph"]["suppressed_edges"]}
            valid_evs: set[str] = set()
            for e in inv["graph"]["edges"]:
                valid_evs.update(e["evidence_ids"])
            for se in inv["graph"]["suppressed_edges"]:
                valid_evs.update(se["evidence_ids"])
            for lnk in inv["links"]:
                valid_evs.update(lnk["evidence_ids"])

            seen_nodes: list[str] = []
            for st in steps:
                words = st["narrative"].split()
                self.assertLessEqual(
                    len(words),
                    60,
                    f"Narrative exceeded 60 words ({len(words)}): {st['narrative']}",
                )
                lower_narr = st["narrative"].lower()
                for fw in FORBIDDEN_WORDS:
                    self.assertNotIn(fw, lower_narr, f"Forbidden word {fw!r} in {st['narrative']}")

                for nid in st["node_ids"]:
                    self.assertIn(nid, valid_nodes)
                    seen_nodes.append(nid)
                for eid in st["edge_ids"]:
                    self.assertIn(eid, valid_edges)
                for seid in st["suppressed_edge_ids"]:
                    self.assertIn(seid, valid_supp)
                for evid in st["evidence_ids"]:
                    self.assertIn(evid, valid_evs)

            # Every discovered node (+ seed) revealed exactly once
            self.assertEqual(len(seen_nodes), len(set(seen_nodes)), "Duplicate node revealed across steps")
            self.assertEqual(set(seen_nodes), valid_nodes)

    def test_clues_set_aside_mentions_shared_hosting_ips_and_wildcard_cert(self) -> None:
        r = self.client.post(
            "/api/replay",
            json={"seed": "trafficdues@examplebank", "depth": 4, "min_conf": 0.35},
        )
        self.assertEqual(r.status_code, 200)
        steps = r.json()["steps"]
        clues_step = next(st for st in steps if st["title"] == "Clues set aside")
        text = clues_step["narrative"].lower()
        self.assertIn("shared-hosting ip", text)
        self.assertIn("wildcard certificate", text)
        self.assertGreater(len(clues_step["suppressed_edge_ids"]), 0)

    def test_unknown_seed_returns_clean_404(self) -> None:
        r = self.client.post("/api/replay", json={"seed": "nonexistent-replay-seed.example"})
        self.assertEqual(r.status_code, 404)
        self.assertIn("Unknown seed", r.json()["detail"])
        self.assertNotIn("Traceback", r.text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
