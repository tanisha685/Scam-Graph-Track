#!/usr/bin/env python3
"""FastAPI TestClient tests for the ScamScope API."""

from __future__ import annotations

import json
import sys
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.main import create_app  # noqa: E402


class TestScamScopeAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._ctx = TestClient(create_app())
        cls.client = cls._ctx.__enter__()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._ctx.__exit__(None, None, None)

    def test_health_and_stats(self) -> None:
        r_health = self.client.get("/api/health")
        self.assertEqual(r_health.status_code, 200)
        body = r_health.json()
        self.assertEqual(body["status"], "ok")
        self.assertGreaterEqual(body["indicators"], 300)

        r_stats = self.client.get("/api/stats")
        self.assertEqual(r_stats.status_code, 200)
        stats_text = r_stats.text.lower()
        self.assertNotIn("campaign", stats_text)
        self.assertNotIn("decoy", stats_text)
        stats_data = r_stats.json()
        self.assertIn("indicators_by_type", stats_data)
        self.assertIn("relationships_by_type", stats_data)
        self.assertGreater(stats_data["total_evidence"], 0)

    def test_campaigns_endpoint_returns_detected_clusters_without_answer_key(self) -> None:
        r = self.client.get("/api/campaigns")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertIn("campaigns", body)
        self.assertGreaterEqual(body["total_campaigns"], 4)
        txt_l = r.text.lower()
        for forbidden in ("answer_key", "evaluation", "fraud", "criminal", "guilty"):
            self.assertNotIn(forbidden, txt_l)

    def test_search_autocomplete(self) -> None:
        r = self.client.get("/api/search", params={"q": "traffic", "limit": 5})
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertLessEqual(len(data["results"]), 5)
        self.assertGreater(len(data["results"]), 0)
        self.assertTrue(all("traffic" in item["value"].lower() for item in data["results"]))

    def test_indicator_and_evidence_endpoints(self) -> None:
        r_ind = self.client.get("/api/indicator/dom_0001")
        self.assertEqual(r_ind.status_code, 200)
        ind_data = r_ind.json()
        self.assertEqual(ind_data["indicator"]["id"], "dom_0001")
        self.assertGreater(len(ind_data["relationships"]), 0)

        ev_id = ind_data["relationships"][0]["evidence_ids"][0]
        r_ev = self.client.get(f"/api/evidence/{ev_id}")
        self.assertEqual(r_ev.status_code, 200)
        self.assertEqual(r_ev.json()["evidence"]["id"], ev_id)

        self.assertEqual(self.client.get("/api/indicator/dom_999999").status_code, 404)
        self.assertEqual(self.client.get("/api/evidence/ev_999999").status_code, 404)

    def test_investigate_returns_graph_with_nodes_and_original_edges(self) -> None:
        t0 = time.perf_counter()
        r = self.client.post(
            "/api/investigate",
            json={"seed": "traffic-check-01.example", "depth": 4, "min_conf": 0.35},
        )
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 10.0)
        self.assertEqual(r.status_code, 200)

        data = r.json()
        self.assertIn("indicators", data)
        self.assertIn("links", data)
        self.assertIn("graph", data)

        graph = data["graph"]
        self.assertGreater(len(graph["nodes"]), 10)
        self.assertGreater(len(graph["edges"]), 10)
        self.assertGreater(len(graph["suppressed_edges"]), 0)

        # Verify graph.nodes shape & seed marker
        seed_nodes = [n for n in graph["nodes"] if n["is_seed"]]
        self.assertEqual(len(seed_nodes), 1)
        self.assertEqual(seed_nodes[0]["hop"], 0)
        for n in graph["nodes"]:
            self.assertLessEqual(n["display_confidence"], 0.95)
            self.assertIn(n["confidence_band"], {"High", "Medium", "Low"})

        # Verify graph.edges are original world relationships (domain <-> fingerprint), not collapsed domain-domain
        node_types = {n["id"]: n["type"] for n in graph["nodes"]}
        for e in graph["edges"]:
            self.assertIn(e["source"], node_types)
            self.assertIn(e["target"], node_types)
            self.assertNotEqual(
                (node_types[e["source"]], node_types[e["target"]]),
                ("domain", "domain"),
                "graph.edges must contain original world relationships, not collapsed domain-domain links",
            )
            self.assertGreater(len(e["evidence_ids"]), 0)
            self.assertIn(e["confidence_band"], {"High", "Medium", "Low"})

    def test_unknown_seed_returns_clean_404_error(self) -> None:
        r = self.client.post("/api/investigate", json={"seed": "does-not-exist-999.example"})
        self.assertEqual(r.status_code, 404)
        body = r.json()
        self.assertIn("detail", body)
        self.assertIn("Unknown seed", body["detail"])
        self.assertNotIn("Traceback", r.text)

        r_cf = self.client.post(
            "/api/casefile?format=json",
            json={"seed": "does-not-exist-999.example"},
        )
        self.assertEqual(r_cf.status_code, 404)
        self.assertNotIn("Traceback", r_cf.text)

    def test_casefile_json_and_pdf_endpoints(self) -> None:
        t0 = time.perf_counter()
        r_json = self.client.post(
            "/api/casefile?format=json",
            json={"seed": "trafficdues@examplebank", "depth": 4, "min_conf": 0.35},
        )
        self.assertLess(time.perf_counter() - t0, 10.0)
        self.assertEqual(r_json.status_code, 200)
        self.assertIn("attachment; filename=", r_json.headers.get("content-disposition", ""))
        self.assertTrue(r_json.headers["content-disposition"].endswith('.json"'))
        case_obj = json.loads(r_json.content.decode("utf-8"))
        self.assertEqual(case_obj["schema_version"], "1.0.0")

        t1 = time.perf_counter()
        r_pdf = self.client.post(
            "/api/casefile?format=pdf",
            json={"seed": "trafficdues@examplebank", "depth": 4, "min_conf": 0.35},
        )
        self.assertLess(time.perf_counter() - t1, 10.0)
        self.assertEqual(r_pdf.status_code, 200)
        self.assertTrue(r_pdf.content.startswith(b"%PDF"))
        self.assertIn("attachment; filename=", r_pdf.headers.get("content-disposition", ""))
        self.assertTrue(r_pdf.headers["content-disposition"].endswith('.pdf"'))

        r_bad = self.client.post(
            "/api/casefile?format=xml",
            json={"seed": "trafficdues@examplebank"},
        )
        self.assertEqual(r_bad.status_code, 422)


if __name__ == "__main__":
    unittest.main(verbosity=2)
