#!/usr/bin/env python3
"""Unit tests for the ScamScope pivot engine (does not read evaluation/answer_key.json)."""

from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

import networkx as nx

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.engine.pivot_engine import PivotEngine  # noqa: E402


class TestPivotEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = PivotEngine(ROOT / "world")
        cls.world = cls.engine.world

    def _non_suppressed_graph(self, exclude_fp: str | None = None) -> nx.Graph:
        """Build an undirected graph of only non-suppressed domain-fingerprint edges."""
        g = nx.Graph()
        for (dom_id, fp_id), edge in self.engine.scorer.domain_fp_scores.items():
            if fp_id == exclude_fp or edge.suppressed:
                continue
            g.add_edge(dom_id, fp_id)
        return g

    def test_weak_ip_hub_does_not_leak_unrelated_tenants(self) -> None:
        ip_nodes = [
            (len(self.world.fingerprint_domains.get(iid, set())), iid)
            for iid, ind in self.world.indicators_by_id.items()
            if ind["type"] == "ip"
        ]
        max_fanout, hub_ip = max(ip_nodes)
        self.assertGreaterEqual(max_fanout, 25)

        tenants = sorted(self.world.fingerprint_domains[hub_ip])
        clean_graph = self._non_suppressed_graph(exclude_fp=hub_ip)

        seed_dom = tenants[0]
        unrelated_tenants = [
            d
            for d in tenants
            if d != seed_dom
            and (
                seed_dom not in clean_graph
                or d not in clean_graph
                or not nx.has_path(clean_graph, seed_dom, d)
            )
        ]
        self.assertGreater(len(unrelated_tenants), 35)

        res = self.engine.pivot(seed_dom)
        returned_ids = {item["id"] for item in res["indicators"]}
        self.assertNotIn(hub_ip, returned_ids)
        for peer in unrelated_tenants:
            self.assertNotIn(peer, returned_ids)

        suppressed_targets = {(s["source"], s["target"]) for s in res["suppressed_links"]}
        self.assertIn((seed_dom, hub_ip), suppressed_targets)

    def test_wildcard_cert_does_not_pull_unrelated_domains(self) -> None:
        cert_nodes = [
            (len(self.world.fingerprint_domains.get(iid, set())), iid)
            for iid, ind in self.world.indicators_by_id.items()
            if ind["type"] == "cert_fingerprint"
        ]
        max_fanout, wildcard_cert = max(cert_nodes)
        self.assertGreaterEqual(max_fanout, 40)

        cert_domains = sorted(self.world.fingerprint_domains[wildcard_cert])
        clean_graph = self._non_suppressed_graph(exclude_fp=wildcard_cert)

        seed_dom = cert_domains[0]
        unrelated_peers = [
            d
            for d in cert_domains
            if d != seed_dom
            and (
                seed_dom not in clean_graph
                or d not in clean_graph
                or not nx.has_path(clean_graph, seed_dom, d)
            )
        ]
        self.assertGreater(len(unrelated_peers), 35)

        res = self.engine.pivot(seed_dom)
        returned_ids = {item["id"] for item in res["indicators"]}
        self.assertNotIn(wildcard_cert, returned_ids)
        for peer in unrelated_peers:
            self.assertNotIn(peer, returned_ids)

    def test_generic_tracking_id_does_not_bridge_isolated_domains(self) -> None:
        trk_nodes = [
            (len(self.world.fingerprint_domains.get(iid, set())), iid)
            for iid, ind in self.world.indicators_by_id.items()
            if ind["type"] == "tracking_id"
        ]
        max_fanout, hub_trk = max(trk_nodes)
        self.assertGreaterEqual(max_fanout, 15)

        stats = self.engine.scorer.fp_stats[hub_trk]
        self.assertGreater(len(stats.isolated_domains), 0)

        isolated_dom = sorted(stats.isolated_domains)[0]
        clean_graph = self._non_suppressed_graph(exclude_fp=hub_trk)
        other_trk_domains = [
            d
            for d in self.world.fingerprint_domains[hub_trk]
            if d != isolated_dom
            and (
                isolated_dom not in clean_graph
                or d not in clean_graph
                or not nx.has_path(clean_graph, isolated_dom, d)
            )
        ]
        self.assertGreater(len(other_trk_domains), 10)

        res = self.engine.pivot(isolated_dom)
        returned_ids = {item["id"] for item in res["indicators"]}
        self.assertNotIn(hub_trk, returned_ids)
        for other in other_trk_domains:
            self.assertNotIn(other, returned_ids)

    def test_links_evidence_confidence_bounds_and_no_duplicates(self) -> None:
        sample_seeds = []
        for target_type in ("domain", "upi", "phone"):
            for ind in self.world.indicators_by_id.values():
                if ind["type"] == target_type:
                    sample_seeds.append(ind["value"])
                    break

        for seed in sample_seeds:
            res = self.engine.pivot(seed, depth=4, min_conf=0.35)
            ids = [item["id"] for item in res["indicators"]]
            self.assertEqual(len(ids), len(set(ids)), f"Duplicate indicators for {seed}")

            for item in res["indicators"]:
                self.assertGreaterEqual(item["path_confidence"], 0.35)
                self.assertLessEqual(item["path_confidence"], 1.0)
                self.assertGreaterEqual(item["hop"], 1)
                self.assertLessEqual(item["hop"], 4)

            for lnk in res["links"]:
                self.assertGreaterEqual(len(lnk["evidence_ids"]), 1)
                for ev_id in lnk["evidence_ids"]:
                    self.assertIn(ev_id, self.world.evidence_by_id)
                self.assertGreaterEqual(lnk["confidence"], 0.0)
                self.assertLessEqual(lnk["confidence"], 1.0)
                self.assertTrue(isinstance(lnk["reason"], str) and len(lnk["reason"]) > 0)

    def test_unknown_seed_raises_clear_value_error(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            self.engine.pivot("nonexistent-seed-xyz.example")
        self.assertIn("Unknown seed", str(ctx.exception))

    def test_runtime_under_10_seconds_for_five_seeds(self) -> None:
        seeds: list[str] = []
        for ind_type in ("domain", "upi", "phone", "kit_id", "email"):
            for ind in self.world.indicators_by_id.values():
                if ind["type"] == ind_type:
                    seeds.append(ind["value"])
                    break
        self.assertEqual(len(seeds), 5)

        for seed in seeds:
            t0 = time.perf_counter()
            res = self.engine.pivot(seed)
            elapsed = time.perf_counter() - t0
            self.assertLess(elapsed, 10.0, f"Seed {seed} took {elapsed:.2f}s")
            self.assertLess(res["runtime_ms"], 10000.0)

    def test_backend_never_mentions_evaluation_or_answer_key(self) -> None:
        backend_dir = ROOT / "backend"
        forbidden = ("answer_key", "evaluation")
        hits: list[str] = []
        for path in backend_dir.rglob("*"):
            if path.is_file() and path.suffix in {".py", ".json", ".txt", ".md"}:
                text = path.read_text(encoding="utf-8", errors="ignore").lower()
                for token in forbidden:
                    if token in text:
                        hits.append(f"{path.relative_to(ROOT)}:{token}")
        self.assertEqual(hits, [], f"Forbidden references found under backend/: {hits}")

    def test_tier_upi_seed_returns_more_than_20_indicators(self) -> None:
        tier_upis = [
            iid
            for iid, ind in self.world.indicators_by_id.items()
            if ind["type"] == "upi" and 10 <= len(self.world.fingerprint_domains.get(iid, set())) <= 22
        ]
        self.assertGreater(len(tier_upis), 0)
        for upi_id in tier_upis:
            res = self.engine.pivot(upi_id)
            self.assertGreater(
                len(res["indicators"]),
                20,
                f"Expected >20 indicators when seeding tier UPI {upi_id}, got {len(res['indicators'])}",
            )

    def test_no_tier_upi_carries_bridge_fingerprint_flag(self) -> None:
        tier_upis = [
            iid
            for iid, ind in self.world.indicators_by_id.items()
            if ind["type"] == "upi" and len(self.world.fingerprint_domains.get(iid, set())) >= 10
        ]
        self.assertGreater(len(tier_upis), 0)
        for upi_id in tier_upis:
            stats = self.engine.scorer.fp_stats[upi_id]
            self.assertFalse(stats.is_bridge, f"UPI {upi_id} unexpectedly flagged as bridge")
            self.assertFalse(any("bridge_fingerprint" in fl for fl in stats.flags))

    def test_kit_901_and_trk_0001_carry_bridge_fingerprint_flag(self) -> None:
        for val in ("KIT-901", "TRK-0001"):
            fp_id = self.world.id_by_value[val]
            stats = self.engine.scorer.fp_stats[fp_id]
            self.assertTrue(stats.is_bridge, f"{val} ({fp_id}) should be flagged as bridge_fingerprint")
            self.assertTrue(any("bridge_fingerprint" in fl for fl in stats.flags))

    def test_fanout_5_phone_has_no_bridge_flag(self) -> None:
        phones_f5 = [
            iid
            for iid, ind in self.world.indicators_by_id.items()
            if ind["type"] == "phone" and len(self.world.fingerprint_domains.get(iid, set())) == 5
        ]
        self.assertGreater(len(phones_f5), 0)
        for phn_id in phones_f5:
            stats = self.engine.scorer.fp_stats[phn_id]
            self.assertFalse(stats.is_bridge)
            self.assertEqual(stats.flags, ())

    def test_display_confidence_capped_at_095_and_bands_valid(self) -> None:
        for seed_type in ("domain", "upi", "phone"):
            seed_id = next(
                iid for iid, ind in self.world.indicators_by_id.items() if ind["type"] == seed_type
            )
            res = self.engine.pivot(seed_id)
            for item in res["indicators"]:
                self.assertIn("display_confidence", item)
                self.assertIn("confidence_band", item)
                self.assertLessEqual(item["display_confidence"], 0.95)
                self.assertIn(item["confidence_band"], {"High", "Medium", "Low"})
            for lnk in res["links"]:
                self.assertIn("display_confidence", lnk)
                self.assertIn("confidence_band", lnk)
                self.assertLessEqual(lnk["display_confidence"], 0.95)
                self.assertLessEqual(lnk["confidence"], 0.95)
                self.assertIn(lnk["confidence_band"], {"High", "Medium", "Low"})
                self.assertTrue(
                    lnk["reason"].endswith(f"Confidence: {lnk['confidence_band']}.")
                )

    def test_bridge_flags_match_contributing_signals_on_200_links(self) -> None:
        sampled_links: list[dict[str, object]] = []
        for iid, ind in self.world.indicators_by_id.items():
            if ind["type"] == "domain":
                res = self.engine.pivot(iid)
                for lnk in res["links"]:
                    sampled_links.append(lnk)
                    if len(sampled_links) >= 200:
                        break
            if len(sampled_links) >= 200:
                break

        self.assertGreaterEqual(len(sampled_links), 200)
        for lnk in sampled_links[:200]:
            contrib_vals = {
                str(sig["value"]) for sig in lnk.get("contributing_signals", [])
            }
            for flag in lnk["flags"]:
                if flag.startswith("bridge_fingerprint:"):
                    self.assertTrue(
                        any(val in flag for val in contrib_vals),
                        f"Bridge flag {flag!r} does not name any contributing signal {contrib_vals}",
                    )

    def test_phone_link_between_campaign_domains_has_no_bridge_flag(self) -> None:
        phones_f5 = [
            iid
            for iid, ind in self.world.indicators_by_id.items()
            if ind["type"] == "phone" and len(self.world.fingerprint_domains.get(iid, set())) == 5
        ]
        self.assertGreater(len(phones_f5), 0)
        phn_id = phones_f5[0]
        phn_doms = sorted(self.world.fingerprint_domains[phn_id])
        res = self.engine.pivot(phn_doms[0])

        # Find domain-to-domain link with displays_phone whose primary signal is not a bridge
        phone_dom_links = [
            lnk
            for lnk in res["links"]
            if lnk["relationship"] == "displays_phone"
            and self.world.indicators_by_id[lnk["target"]]["type"] == "domain"
            and any(sig["id"] == phn_id for sig in lnk.get("contributing_signals", []))
            and not any(
                self.engine.scorer.fp_stats[sig["id"]].is_bridge
                for sig in lnk.get("contributing_signals", [])
            )
        ]
        self.assertGreater(len(phone_dom_links), 0)
        for lnk in phone_dom_links:
            self.assertFalse(
                any("bridge_fingerprint" in fl for fl in lnk["flags"]),
                f"Unexpected bridge flag on phone link {lnk}",
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
