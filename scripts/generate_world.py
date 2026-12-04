#!/usr/bin/env python3
"""Deterministic synthetic dataset generator for ScamScope Module 1.

Generates fictional scam-infrastructure indicators, relationships, evidence,
and a separate evaluation answer key using only the Python standard library.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import random
from pathlib import Path


EPOCH_START = dt.datetime(2026, 6, 1, 0, 0, 0, tzinfo=dt.timezone.utc)
WINDOW_DAYS = 90  # All timestamps fall inside [EPOCH_START, EPOCH_START + 90 days)


def iso_ts(day_offset: float, rng: random.Random | None = None) -> str:
    """Convert a fractional day offset inside the 90-day window to an ISO-8601 UTC string."""
    clamped = max(0.0, min(float(WINDOW_DAYS) - 0.001, day_offset))
    seconds = int(clamped * 86400)
    if rng is not None:
        seconds += rng.randint(0, 3599)
    max_seconds = WINDOW_DAYS * 86400 - 1
    seconds = max(0, min(max_seconds, seconds))
    stamp = EPOCH_START + dt.timedelta(seconds=seconds)
    return stamp.strftime("%Y-%m-%dT%H:%M:%SZ")


class WorldBuilder:
    """Constructs the synthetic indicator graph, evidence, and answer key."""

    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)
        self.indicators: list[dict[str, str]] = []
        self.relationships: list[dict[str, object]] = []
        self.evidence: list[dict[str, object]] = []

        self._type_counters: dict[str, int] = {
            "domain": 0,
            "ip": 0,
            "upi": 0,
            "phone": 0,
            "cert_fingerprint": 0,
            "kit_id": 0,
            "tracking_id": 0,
            "email": 0,
        }
        self._id_prefixes: dict[str, str] = {
            "domain": "dom",
            "ip": "ip",
            "upi": "upi",
            "phone": "phn",
            "cert_fingerprint": "cert",
            "kit_id": "kit",
            "tracking_id": "trk",
            "email": "eml",
        }
        self._rel_counter = 0
        self._ev_counter = 0
        self._by_id: dict[str, dict[str, str]] = {}
        self._seen_values: set[tuple[str, str]] = set()
        self._edge_keys: set[tuple[str, str, str]] = set()

        self._used_ips: set[str] = set()
        self._used_phones: set[str] = set()
        self._used_certs: set[str] = set()

    def add_indicator(
        self,
        ind_type: str,
        value: str,
        first_day: float,
        last_day: float,
    ) -> str:
        """Register a unique indicator and return its ID."""
        if (ind_type, value) in self._seen_values:
            raise ValueError(f"Duplicate indicator value: {(ind_type, value)}")
        if last_day < first_day:
            last_day = first_day
        self._seen_values.add((ind_type, value))
        self._type_counters[ind_type] += 1
        ind_id = f"{self._id_prefixes[ind_type]}_{self._type_counters[ind_type]:04d}"
        first_seen = iso_ts(first_day)
        last_seen = iso_ts(last_day)
        if last_seen < first_seen:
            last_seen = first_seen
        record = {
            "id": ind_id,
            "type": ind_type,
            "value": value,
            "first_seen": first_seen,
            "last_seen": last_seen,
        }
        self.indicators.append(record)
        self._by_id[ind_id] = record
        return ind_id

    def next_ip(self, subnet_prefix: str) -> str:
        """Generate a unique synthetic IP in one of the three RFC 5737 test-net ranges."""
        for _ in range(500):
            host = self.rng.randint(10, 249)
            candidate = f"{subnet_prefix}.{host}"
            if candidate not in self._used_ips:
                self._used_ips.add(candidate)
                return candidate
        raise RuntimeError(f"Exhausted IPs in {subnet_prefix}")

    def next_phone(self) -> str:
        """Generate a unique synthetic +91-00000-NNNNN phone number."""
        for _ in range(1000):
            num = self.rng.randint(10000, 99999)
            candidate = f"+91-00000-{num:05d}"
            if candidate not in self._used_phones:
                self._used_phones.add(candidate)
                return candidate
        raise RuntimeError("Exhausted phone pool")

    def next_cert(self) -> str:
        """Generate a unique synthetic SHA-256 certificate fingerprint."""
        for _ in range(500):
            digest = "".join(self.rng.choice("0123456789abcdef") for _ in range(64))
            candidate = f"sha256:{digest}"
            if candidate not in self._used_certs:
                self._used_certs.add(candidate)
                return candidate
        raise RuntimeError("Exhausted cert pool")

    def _make_evidence(
        self,
        rel_type: str,
        src_id: str,
        tgt_id: str,
        obs_day: float,
    ) -> list[str]:
        """Create 1-2 factual evidence records supporting a relationship."""
        src = self._by_id[src_id]
        tgt = self._by_id[tgt_id]
        src_val = src["value"]
        tgt_val = tgt["value"]

        templates: dict[str, tuple[str, list[str], str]] = {
            "resolves_to": (
                "passive_dns",
                ["synthetic-dns-probe-1", "synthetic-dns-probe-2"],
                f"Passive DNS observed {src_id} ({src_val}) resolving to {tgt_val}",
            ),
            "uses_cert": (
                "tls_handshake",
                ["synthetic-cert-observer"],
                f"TLS handshake with {src_id} ({src_val}) presented certificate {tgt_val}",
            ),
            "uses_kit": (
                "dom_snapshot",
                ["synthetic-crawler-A", "synthetic-crawler-B"],
                f"Page source of {src_id} loads kit {tgt_val}",
            ),
            "uses_tracking_id": (
                "html_telemetry",
                ["synthetic-crawler-A", "synthetic-crawler-B"],
                f"Rendered HTML of {src_id} embeds tracking identifier {tgt_val}",
            ),
            "collects_payment_to": (
                "payment_probe",
                ["synthetic-checkout-inspector"],
                f"Payment checkout on {src_id} directs settlement to {tgt_val}",
            ),
            "displays_phone": (
                "page_text_extract",
                ["synthetic-crawler-B"],
                f"Support panel on {src_id} displays contact number {tgt_val}",
            ),
            "registered_with_email": (
                "whois_record",
                ["synthetic-whois-mirror"],
                f"Registration record for {src_id} lists contact {tgt_val}",
            ),
            "hosted_on_same_asn": (
                "bgp_routing_table",
                ["synthetic-asn-mapper"],
                f"Routing snapshot places {src_id} and {tgt_id} on the same autonomous system",
            ),
            "same_registrar": (
                "registrar_registry",
                ["synthetic-whois-mirror"],
                f"Registry snapshot shows {src_id} and {tgt_id} share the same registrar handle",
            ),
            "similar_name": (
                "lexical_similarity",
                ["synthetic-lexical-scanner"],
                f"Lexical analyzer flagged label overlap between {src_id} ({src_val}) and {tgt_id} ({tgt_val})",
            ),
        }

        kind, scanners, desc = templates[rel_type]
        ev_ids: list[str] = []
        count = 2 if (rel_type in {"resolves_to", "uses_kit", "collects_payment_to"} and self.rng.random() < 0.25) else 1
        for i in range(count):
            self._ev_counter += 1
            ev_id = f"ev_{self._ev_counter:05d}"
            scanner = scanners[i % len(scanners)]
            ts = iso_ts(obs_day + (0.05 * i), self.rng)
            self.evidence.append(
                {
                    "id": ev_id,
                    "kind": kind,
                    "description": desc,
                    "observed_at": ts,
                    "source": scanner,
                }
            )
            ev_ids.append(ev_id)
        return ev_ids

    def add_relationship(
        self,
        source_id: str,
        target_id: str,
        rel_type: str,
        obs_day: float,
    ) -> str | None:
        """Add an observed fact relationship and its backing evidence."""
        key = (source_id, target_id, rel_type)
        if key in self._edge_keys:
            return None
        self._edge_keys.add(key)

        ev_ids = self._make_evidence(rel_type, source_id, target_id, obs_day)
        self._rel_counter += 1
        rel_id = f"rel_{self._rel_counter:05d}"
        self.relationships.append(
            {
                "id": rel_id,
                "source": source_id,
                "target": target_id,
                "type": rel_type,
                "evidence_ids": ev_ids,
                "observed_at": iso_ts(obs_day, self.rng),
            }
        )
        return rel_id


def build_world(seed: int) -> tuple[dict[str, object], dict[str, object]]:
    """Build the entire synthetic world and matching evaluation answer key."""
    wb = WorldBuilder(seed)

    # ------------------------------------------------------------------
    # 1. Shared / Decoy pivot infrastructure (NOT owned by any campaign)
    # ------------------------------------------------------------------
    shared_ips = [
        wb.add_indicator("ip", wb.next_ip("198.51.100"), 0.5, 89.5),
        wb.add_indicator("ip", wb.next_ip("203.0.113"), 0.5, 89.5),
        wb.add_indicator("ip", wb.next_ip("192.0.2"), 0.5, 89.5),
    ]
    shared_kit_alpha_gamma = wb.add_indicator("kit_id", "KIT-901", 2.0, 88.0)
    wildcard_cdn_cert = wb.add_indicator("cert_fingerprint", wb.next_cert(), 0.2, 89.8)
    generic_analytics_trk = wb.add_indicator("tracking_id", "TRK-0001", 0.3, 89.7)

    # ------------------------------------------------------------------
    # 2. Four hidden campaigns (each 60-90 indicators, tiered multi-hop)
    # ------------------------------------------------------------------
    campaign_specs = [
        {
            "key": "alpha",
            "name": "Traffic Fine Portal Cluster",
            "scenario": "Fake e-challan payment portals impersonating automated road penalty notices.",
            "subnets": ["192.0.2", "198.51.100"],
            "domain_stems": [
                "traffic-check",
                "echallan-pay",
                "road-fine",
                "speed-notice",
                "signal-dues",
                "highway-toll",
                "ticket-clear",
                "vehicle-fine",
                "lane-penalty",
                "urban-challan",
                "metro-fine",
                "road-dues",
                "transit-penalty",
            ],
            "kits": ["KIT-101"],
            "tracking_ids": ["TRK-1101", "TRK-1102"],
            "upis": ["challandesk1@examplebank", "trafficdues@examplebank", "roadpay03@examplebank"],
            "emails": ["ops-alpha1@mail.example", "dns-alpha2@mail.example", "billing-alpha3@mail.example"],
            "shared_kit": shared_kit_alpha_gamma,
            "analytics_trap": False,
        },
        {
            "key": "beta",
            "name": "Parcel Customs Fee Cluster",
            "scenario": "Fake courier delivery alerts requesting redelivery or customs clearance fees.",
            "subnets": ["198.51.100", "203.0.113"],
            "domain_stems": [
                "parcel-track",
                "dispatch-hub",
                "express-drop",
                "customs-fee",
                "redelivery-desk",
                "freight-alert",
                "package-hold",
                "post-notice",
                "cargo-clear",
                "transit-parcel",
                "courier-release",
                "drop-confirm",
                "mail-dispatch",
            ],
            "kits": ["KIT-201", "KIT-202"],
            "tracking_ids": ["TRK-2201", "TRK-2202"],
            "upis": ["parcelduty1@examplebank", "dispatchfee@examplebank", "redeliver02@examplebank"],
            "emails": ["ops-beta1@mail.example", "node-beta2@mail.example", "desk-beta3@mail.example"],
            "shared_kit": None,
            "analytics_trap": True,
        },
        {
            "key": "gamma",
            "name": "Account Verification Portal Cluster",
            "scenario": "Fake KYC update warnings urging immediate identity and wallet verification.",
            "subnets": ["203.0.113", "192.0.2"],
            "domain_stems": [
                "kyc-verify",
                "acct-recheck",
                "id-update",
                "wallet-sync",
                "profile-renew",
                "compliance-desk",
                "ledger-check",
                "vault-confirm",
                "member-kyc",
                "status-reverify",
                "access-renew",
                "record-confirm",
                "client-kyc",
            ],
            "kits": ["KIT-301"],
            "tracking_ids": ["TRK-3301", "TRK-3302"],
            "upis": ["kycverify1@examplebank", "acctcheck@examplebank", "reverify04@examplebank"],
            "emails": ["ops-gamma1@mail.example", "portal-gamma2@mail.example", "reg-gamma3@mail.example"],
            "shared_kit": shared_kit_alpha_gamma,
            "analytics_trap": False,
        },
        {
            "key": "delta",
            "name": "Remote Task Payout Cluster",
            "scenario": "Fake task and remote job portals collecting registration and task-unlock deposits.",
            "subnets": ["192.0.2", "203.0.113"],
            "domain_stems": [
                "daily-tasks",
                "remote-gig",
                "micro-earn",
                "work-bonus",
                "task-payout",
                "shift-portal",
                "job-register",
                "eval-work",
                "flex-tasks",
                "payout-desk",
                "quota-bonus",
                "online-shifts",
                "task-assign",
            ],
            "kits": ["KIT-401", "KIT-402"],
            "tracking_ids": ["TRK-4401", "TRK-4402"],
            "upis": ["taskdeposit1@examplebank", "gigregfee@examplebank", "bonusunlock@examplebank"],
            "emails": ["ops-delta1@mail.example", "hr-delta2@mail.example", "payout-delta3@mail.example"],
            "shared_kit": None,
            "analytics_trap": True,
        },
    ]

    campaigns_answer: dict[str, dict[str, object]] = {}
    campaign_artifacts: dict[str, dict[str, object]] = {}

    for c_idx, spec in enumerate(campaign_specs):
        ckey = spec["key"]
        c_ids: list[str] = []

        # Dedicated campaign infrastructure partitioned across tiers so multi-hop
        # chains are strictly enforced without 1-hop shortcuts.
        # Tier 0/1 infra (directly attached to D0 and Tier 1 domains):
        ip_1 = wb.add_indicator("ip", wb.next_ip(spec["subnets"][0]), 1.0, 88.0)
        cert_1 = wb.add_indicator("cert_fingerprint", wb.next_cert(), 1.0, 65.0)
        kit_1 = wb.add_indicator("kit_id", spec["kits"][0], 1.0, 88.5)
        trk_1 = wb.add_indicator("tracking_id", spec["tracking_ids"][0], 1.0, 88.0)
        upi_1 = wb.add_indicator("upi", spec["upis"][0], 1.0, 58.0)
        phn_1 = wb.add_indicator("phone", wb.next_phone(), 1.0, 60.0)
        eml_1 = wb.add_indicator("email", spec["emails"][0], 1.0, 55.0)

        # Tier 1/2 bridge infra (attached to Tier 1 domains and Tier 2 domains):
        ip_2 = wb.add_indicator("ip", wb.next_ip(spec["subnets"][1]), 12.0, 89.0)
        ip_3 = wb.add_indicator("ip", wb.next_ip(spec["subnets"][0]), 24.0, 89.0)
        cert_2 = wb.add_indicator("cert_fingerprint", wb.next_cert(), 18.0, 89.0)
        kit_2 = (
            wb.add_indicator("kit_id", spec["kits"][1], 20.0, 89.0)
            if len(spec["kits"]) > 1
            else None
        )
        trk_2 = wb.add_indicator("tracking_id", spec["tracking_ids"][1], 22.0, 89.0)
        upi_2 = wb.add_indicator("upi", spec["upis"][1], 15.0, 87.0)
        phn_2 = wb.add_indicator("phone", wb.next_phone(), 15.0, 75.0)
        phn_3 = wb.add_indicator("phone", wb.next_phone(), 30.0, 89.0)
        eml_2 = wb.add_indicator("email", spec["emails"][1], 22.0, 85.0)

        # Tier 2/3 bridge infra (attached to Tier 2 domains and Tier 3 domains):
        ip_4 = wb.add_indicator("ip", wb.next_ip(spec["subnets"][1]), 35.0, 89.5)
        ip_5 = wb.add_indicator("ip", wb.next_ip(spec["subnets"][0]), 50.0, 89.5)
        cert_3 = wb.add_indicator("cert_fingerprint", wb.next_cert(), 40.0, 89.5)
        upi_3 = wb.add_indicator("upi", spec["upis"][2], 42.0, 89.5)
        phn_4 = wb.add_indicator("phone", wb.next_phone(), 48.0, 89.5)
        eml_3 = wb.add_indicator("email", spec["emails"][2], 45.0, 89.5)

        infra_nodes = [
            ip_1, ip_2, ip_3, ip_4, ip_5,
            cert_1, cert_2, cert_3,
            kit_1, trk_1, trk_2,
            upi_1, upi_2, upi_3,
            phn_1, phn_2, phn_3, phn_4,
            eml_1, eml_2, eml_3,
        ]
        if kit_2 is not None:
            infra_nodes.append(kit_2)
        c_ids.extend(infra_nodes)

        # Create 52 domains across 3 temporal waves:
        # Wave 1 (17 domains): days 1..32
        # Wave 2 (17 domains): days 26..63
        # Wave 3 (18 domains): days 56..89
        stems = spec["domain_stems"]
        domains: list[tuple[str, int, float, float]] = []
        for idx in range(52):
            stem = stems[idx % len(stems)]
            suffix = (idx // len(stems)) * 10 + (idx % 10) + 1
            if idx < 17:
                wave = 1
                f_day = 1.0 + (idx * 0.7)
                l_day = min(34.0, f_day + 16.0 + wb.rng.uniform(4.0, 12.0))
            elif idx < 34:
                wave = 2
                f_day = 26.0 + ((idx - 17) * 0.8)
                l_day = min(65.0, f_day + 18.0 + wb.rng.uniform(5.0, 14.0))
            else:
                wave = 3
                f_day = 56.0 + ((idx - 34) * 0.6)
                l_day = 85.0 + wb.rng.uniform(1.0, 4.5)

            d_val = f"{stem}-{suffix:02d}.example"
            d_id = wb.add_indicator("domain", d_val, f_day, l_day)
            domains.append((d_id, wave, f_day, l_day))
            c_ids.append(d_id)

        # Partition domains into tiers:
        # D0 = domains[0] (Tier 0, Wave 1 seed)
        # Tier 1 = domains[1:18] (17 domains: mix of waves 1, 2, 3)
        #   Wait: let's distribute waves across tiers so each wave reuses fingerprints!
        # Let's index carefully across waves:
        #   D0 = domains[0] (wave 1)
        #   Tier 1 (17 domains): domains[1..6] (w1), domains[17..22] (w2), domains[34..38] (w3) -> 6+6+5 = 17
        #   Tier 2 (17 domains): domains[7..11] (w1), domains[23..28] (w2), domains[39..44] (w3) -> 5+6+6 = 17
        #   Tier 3 (17 domains): domains[12..16] (w1), domains[29..33] (w2), domains[45..51] (w3) -> 5+5+7 = 17
        d0_id, _, d0_f, d0_l = domains[0]
        tier1 = domains[1:7] + domains[17:23] + domains[34:39]
        tier2 = domains[7:12] + domains[23:29] + domains[39:45]
        tier3 = domains[12:17] + domains[29:34] + domains[45:52]

        # Wire Tier 0 (D0) -> Tier-0 infra
        wb.add_relationship(d0_id, ip_1, "resolves_to", d0_f + 0.5)
        wb.add_relationship(d0_id, cert_1, "uses_cert", d0_f + 0.6)
        wb.add_relationship(d0_id, kit_1, "uses_kit", d0_f + 0.7)
        wb.add_relationship(d0_id, trk_1, "uses_tracking_id", d0_f + 0.8)
        wb.add_relationship(d0_id, upi_1, "collects_payment_to", d0_f + 1.0)
        wb.add_relationship(d0_id, phn_1, "displays_phone", d0_f + 1.1)
        wb.add_relationship(d0_id, eml_1, "registered_with_email", d0_f + 0.2)

        # Wire Tier 1: connects to Tier-0 infra (hop 2 from D0) AND introduces Tier-1/2 bridge infra (hop 3)
        # Reserve tier1[0] as the pristine multi-hop chain pivot: D0 -> cert_1 -> tier1[0] -> upi_2 -> tier2[0] -> cert_3 -> tier3[0]
        for i, (d_id, wave, f_day, l_day) in enumerate(tier1):
            obs = f_day + 0.5
            if i == 0:
                # Pristine chain pivot: only cert_1 (from D0) and upi_2 (to Tier 2), plus dedicated ip_2
                wb.add_relationship(d_id, cert_1, "uses_cert", obs)
                wb.add_relationship(d_id, upi_2, "collects_payment_to", obs + 1.0)
                wb.add_relationship(d_id, ip_2, "resolves_to", obs + 0.2)
                continue

            # Connect to 1-2 Tier-0 pivots so Wave 1/2/3 reuse fingerprints
            if i % 3 == 0:
                wb.add_relationship(d_id, cert_1, "uses_cert", obs)
            elif i % 3 == 1:
                wb.add_relationship(d_id, kit_1, "uses_kit", obs)
            else:
                wb.add_relationship(d_id, trk_1, "uses_tracking_id", obs)

            if i % 4 == 0:
                wb.add_relationship(d_id, upi_1, "collects_payment_to", obs + 0.4)
            elif i % 4 == 1:
                wb.add_relationship(d_id, phn_1, "displays_phone", obs + 0.4)
            elif i % 4 == 2:
                wb.add_relationship(d_id, eml_1, "registered_with_email", obs + 0.1)
            else:
                wb.add_relationship(d_id, ip_1, "resolves_to", obs + 0.2)

            # Attach Tier-1/2 bridge infra
            wb.add_relationship(d_id, ip_2 if i % 2 == 0 else ip_3, "resolves_to", obs + 0.3)
            if i % 2 == 0:
                wb.add_relationship(d_id, cert_2, "uses_cert", obs + 0.6)
                wb.add_relationship(d_id, phn_2, "displays_phone", obs + 0.8)
                wb.add_relationship(d_id, eml_2, "registered_with_email", obs + 0.2)
            else:
                wb.add_relationship(d_id, trk_2, "uses_tracking_id", obs + 0.6)
                wb.add_relationship(d_id, phn_3, "displays_phone", obs + 0.8)
                wb.add_relationship(d_id, upi_2, "collects_payment_to", obs + 0.9)
            if kit_2 is not None and i % 3 == 1:
                wb.add_relationship(d_id, kit_2, "uses_kit", obs + 0.5)

        # Wire Tier 2: connects ONLY to Tier-1/2 bridge infra (hop 4 from D0) AND introduces Tier-2/3 infra (hop 5)
        for i, (d_id, wave, f_day, l_day) in enumerate(tier2):
            obs = f_day + 0.6
            if i == 0:
                # Pristine chain pivot: only upi_2 (from tier1[0]) and cert_3 (to tier3[0]) + ip_4
                wb.add_relationship(d_id, upi_2, "collects_payment_to", obs)
                wb.add_relationship(d_id, cert_3, "uses_cert", obs + 0.5)
                wb.add_relationship(d_id, ip_4, "resolves_to", obs + 0.2)
                continue

            wb.add_relationship(d_id, ip_2 if i % 2 == 0 else ip_3, "resolves_to", obs)
            if i % 2 == 0:
                wb.add_relationship(d_id, cert_2, "uses_cert", obs + 0.3)
                wb.add_relationship(d_id, phn_2, "displays_phone", obs + 0.5)
                wb.add_relationship(d_id, upi_2, "collects_payment_to", obs + 0.7)
            else:
                wb.add_relationship(d_id, trk_2, "uses_tracking_id", obs + 0.3)
                wb.add_relationship(d_id, phn_3, "displays_phone", obs + 0.5)
                wb.add_relationship(d_id, eml_2, "registered_with_email", obs + 0.1)
            if kit_2 is not None and i % 2 == 1:
                wb.add_relationship(d_id, kit_2, "uses_kit", obs + 0.4)

            # Introduce Tier-2/3 bridge infra
            wb.add_relationship(d_id, ip_4 if i % 2 == 0 else ip_5, "resolves_to", obs + 0.9)
            if i % 3 == 0:
                wb.add_relationship(d_id, cert_3, "uses_cert", obs + 1.0)
                wb.add_relationship(d_id, upi_3, "collects_payment_to", obs + 1.1)
            elif i % 3 == 1:
                wb.add_relationship(d_id, phn_4, "displays_phone", obs + 1.0)
                wb.add_relationship(d_id, eml_3, "registered_with_email", obs + 1.1)
            else:
                wb.add_relationship(d_id, upi_3, "collects_payment_to", obs + 1.0)
                wb.add_relationship(d_id, phn_4, "displays_phone", obs + 1.1)

        # Wire Tier 3: connects ONLY to Tier-2/3 bridge infra (hop 6 from D0)
        for i, (d_id, wave, f_day, l_day) in enumerate(tier3):
            obs = f_day + 0.7
            if i == 0:
                wb.add_relationship(d_id, cert_3, "uses_cert", obs)
                wb.add_relationship(d_id, ip_5, "resolves_to", obs + 0.2)
                wb.add_relationship(d_id, upi_3, "collects_payment_to", obs + 0.4)
                continue

            wb.add_relationship(d_id, ip_4 if i % 2 == 0 else ip_5, "resolves_to", obs)
            wb.add_relationship(d_id, cert_3, "uses_cert", obs + 0.3)
            if i % 2 == 0:
                wb.add_relationship(d_id, upi_3, "collects_payment_to", obs + 0.5)
                wb.add_relationship(d_id, eml_3, "registered_with_email", obs + 0.1)
            else:
                wb.add_relationship(d_id, phn_4, "displays_phone", obs + 0.5)
                wb.add_relationship(d_id, upi_3, "collects_payment_to", obs + 0.6)

        # Attach decoy edges ONLY to selected Tier-1 domains (tier1[1..10]) so
        # Tier-2 and Tier-3 remain unreachable in <4 and <6 hops from D0, AND
        # tempting decoy test seeds exist inside Tier 1!
        # Decoy 1 (Shared hosting): 2 Tier-1 domains per shared IP = 6 domains
        for s_idx, shared_ip in enumerate(shared_ips):
            d_a = tier1[1 + s_idx * 2]
            d_b = tier1[2 + s_idx * 2]
            wb.add_relationship(d_a[0], shared_ip, "resolves_to", d_a[2] + 1.5)
            wb.add_relationship(d_b[0], shared_ip, "resolves_to", d_b[2] + 1.5)

        # Decoy 4 (Wildcard CDN cert): 4 Tier-1 domains per campaign
        for w_idx in range(4):
            d_w = tier1[7 + w_idx]
            wb.add_relationship(d_w[0], wildcard_cdn_cert, "uses_cert", d_w[2] + 1.6)

        # Decoy 2 (Shared phishing kit between Alpha and Gamma): 5 Tier-1 domains
        if spec["shared_kit"] is not None:
            for k_idx in range(5):
                d_k = tier1[1 + k_idx]
                wb.add_relationship(d_k[0], spec["shared_kit"], "uses_kit", d_k[2] + 1.7)

        # Decoy 5 (Generic analytics tracking ID trap on Beta and Delta): 1 Tier-1 domain each
        if spec["analytics_trap"]:
            d_t = tier1[11]
            wb.add_relationship(d_t[0], generic_analytics_trk, "uses_tracking_id", d_t[2] + 1.8)

        campaigns_answer[ckey] = {
            "name": spec["name"],
            "scenario": spec["scenario"],
            "indicator_ids": c_ids,
        }
        campaign_artifacts[ckey] = {
            "d0_id": d0_id,
            "tier1": [d[0] for d in tier1],
            "tier2": [d[0] for d in tier2],
            "tier3": [d[0] for d in tier3],
            "upis": [upi_1, upi_2, upi_3],
            "phones": [phn_1, phn_2, phn_3, phn_4],
            "certs": [cert_1, cert_2, cert_3],
            "all_ids": c_ids,
        }

    # ------------------------------------------------------------------
    # 3. Benign sites + remaining decoy wiring
    # ------------------------------------------------------------------
    benign_shared_domains: list[str] = []
    benign_stems = [
        "green-bakery", "cedar-books", "north-clinic", "lakeview-crafts",
        "civic-museum", "pine-hardware", "valley-optics", "harbor-tea",
        "meadow-florist", "stone-pottery", "river-cycles", "hilltop-dairy",
        "amber-tailors", "maple-stationery", "oak-furniture", "sunny-nursery",
        "clear-dental", "bright-tutoring", "metro-print", "local-grocer",
        "craft-leather", "silver-frames", "garden-seeds", "corner-cafe",
    ]
    benign_ips = [
        wb.add_indicator("ip", wb.next_ip("192.0.2"), 0.5, 89.5),
        wb.add_indicator("ip", wb.next_ip("198.51.100"), 0.5, 89.5),
        wb.add_indicator("ip", wb.next_ip("203.0.113"), 0.5, 89.5),
        wb.add_indicator("ip", wb.next_ip("192.0.2"), 0.5, 89.5),
        wb.add_indicator("ip", wb.next_ip("198.51.100"), 0.5, 89.5),
        wb.add_indicator("ip", wb.next_ip("203.0.113"), 0.5, 89.5),
    ]
    benign_emails = [
        wb.add_indicator("email", "webmaster-01@mail.example", 0.5, 89.5),
        wb.add_indicator("email", "admin-studio@mail.example", 0.5, 89.5),
        wb.add_indicator("email", "ops-agency@mail.example", 0.5, 89.5),
        wb.add_indicator("email", "hostmaster-04@mail.example", 0.5, 89.5),
        wb.add_indicator("email", "domains-civic@mail.example", 0.5, 89.5),
        wb.add_indicator("email", "support-local@mail.example", 0.5, 89.5),
    ]
    benign_certs = [
        wb.add_indicator("cert_fingerprint", wb.next_cert(), 0.5, 89.5),
        wb.add_indicator("cert_fingerprint", wb.next_cert(), 0.5, 89.5),
        wb.add_indicator("cert_fingerprint", wb.next_cert(), 0.5, 89.5),
        wb.add_indicator("cert_fingerprint", wb.next_cert(), 0.5, 89.5),
    ]

    # Decoy 1: 40 benign domains per shared IP (total 120 benign + 8 scam = 48 domains per IP, within 25-60)
    for ip_idx, shared_ip in enumerate(shared_ips):
        for j in range(40):
            stem = benign_stems[(ip_idx * 40 + j) % len(benign_stems)]
            num = 100 + ip_idx * 40 + j
            f_day = wb.rng.uniform(0.5, 25.0)
            l_day = wb.rng.uniform(65.0, 89.5)
            bd_id = wb.add_indicator("domain", f"{stem}-{num}.example", f_day, l_day)
            benign_shared_domains.append(bd_id)
            wb.add_relationship(bd_id, shared_ip, "resolves_to", f_day + 0.5)
            wb.add_relationship(
                bd_id,
                benign_emails[(ip_idx + j) % len(benign_emails)],
                "registered_with_email",
                f_day + 0.2,
            )
            if j < 6:
                # 18 of these shared-hosting benign sites also sit behind the wildcard CDN cert
                wb.add_relationship(bd_id, wildcard_cdn_cert, "uses_cert", f_day + 1.0)
            else:
                wb.add_relationship(
                    bd_id,
                    benign_certs[j % len(benign_certs)],
                    "uses_cert",
                    f_day + 1.0,
                )

    # Decoy 4 extra standalone benign CDN sites (14 sites -> total 16 scam + 18 + 14 = 48 domains on wildcard cert!)
    benign_cdn_domains: list[str] = []
    for j in range(14):
        f_day = wb.rng.uniform(1.0, 20.0)
        l_day = wb.rng.uniform(70.0, 89.5)
        bd_id = wb.add_indicator("domain", f"cloud-static-{j + 1:02d}.example", f_day, l_day)
        benign_cdn_domains.append(bd_id)
        wb.add_relationship(bd_id, wildcard_cdn_cert, "uses_cert", f_day + 0.5)
        wb.add_relationship(bd_id, benign_ips[j % 3], "resolves_to", f_day + 0.3)
        wb.add_relationship(bd_id, benign_emails[j % len(benign_emails)], "registered_with_email", f_day + 0.1)

    # Decoy 5: 18 benign web-agency domains sharing TRK-0001 (plus 2 scam domains in Beta & Delta = 20 total)
    benign_agency_domains: list[str] = []
    for j in range(18):
        f_day = wb.rng.uniform(1.0, 15.0)
        l_day = wb.rng.uniform(72.0, 89.5)
        bd_id = wb.add_indicator("domain", f"agency-client-{j + 1:02d}.example", f_day, l_day)
        benign_agency_domains.append(bd_id)
        wb.add_relationship(bd_id, generic_analytics_trk, "uses_tracking_id", f_day + 0.5)
        wb.add_relationship(bd_id, benign_ips[3 + (j % 3)], "resolves_to", f_day + 0.2)
        wb.add_relationship(bd_id, benign_certs[j % len(benign_certs)], "uses_cert", f_day + 0.4)
        wb.add_relationship(bd_id, benign_emails[2], "registered_with_email", f_day + 0.1)

    # Decoy 3: 10 legit lookalike benign domains sharing registrar, ASN, and similar_name with Tier-1 campaign domains
    lookalike_specs = [
        ("traffic-fines-info.example", "alpha", 12),
        ("road-penalty-faq.example", "alpha", 13),
        ("echallan-guide-portal.example", "alpha", 14),
        ("parcel-delivery-faq.example", "beta", 12),
        ("customs-rules-info.example", "beta", 13),
        ("express-rates-guide.example", "beta", 14),
        ("kyc-guidelines-info.example", "gamma", 12),
        ("account-verify-faq.example", "gamma", 13),
        ("remote-work-guide.example", "delta", 12),
        ("task-careers-info.example", "delta", 13),
    ]
    lookalike_ids: list[str] = []
    lookalike_by_campaign: dict[str, list[str]] = {"alpha": [], "beta": [], "gamma": [], "delta": []}
    for idx, (dom_val, target_camp, t1_idx) in enumerate(lookalike_specs):
        f_day = wb.rng.uniform(1.0, 10.0)
        l_day = wb.rng.uniform(78.0, 89.5)
        lk_id = wb.add_indicator("domain", dom_val, f_day, l_day)
        lookalike_ids.append(lk_id)
        lookalike_by_campaign[target_camp].append(lk_id)

        wb.add_relationship(lk_id, benign_ips[idx % len(benign_ips)], "resolves_to", f_day + 0.3)
        wb.add_relationship(lk_id, benign_certs[idx % len(benign_certs)], "uses_cert", f_day + 0.4)
        wb.add_relationship(lk_id, benign_emails[4], "registered_with_email", f_day + 0.1)

        camp_dom = campaign_artifacts[target_camp]["tier1"][t1_idx]
        wb.add_relationship(lk_id, camp_dom, "similar_name", f_day + 2.0)
        wb.add_relationship(lk_id, camp_dom, "same_registrar", f_day + 2.1)
        wb.add_relationship(lk_id, camp_dom, "hosted_on_same_asn", f_day + 2.2)

    # ------------------------------------------------------------------
    # 4. Evaluation Answer Key (decoys + 12 diverse test seeds)
    # ------------------------------------------------------------------
    decoys_answer = [
        {
            "kind": "shared_hosting",
            "indicator_ids": shared_ips,
            "why_it_is_a_decoy": (
                "Three shared hosting IPs each serve 40 unrelated benign sites alongside "
                "domains from all four scam clusters, so resolving_to these IPs is a false bridge."
            ),
        },
        {
            "kind": "shared_phishing_kit",
            "indicator_ids": [shared_kit_alpha_gamma],
            "why_it_is_a_decoy": (
                "KIT-901 is reused by both Alpha and Gamma domains, while each keeps separate "
                "UPI IDs, certificates, phones, and tracking IDs."
            ),
        },
        {
            "kind": "legit_lookalike",
            "indicator_ids": lookalike_ids,
            "why_it_is_a_decoy": (
                "Ten benign informational domains resemble scam domain names and share a registrar "
                "and ASN with campaign domains, but share no kit, UPI, cert, or tracking infrastructure."
            ),
        },
        {
            "kind": "wildcard_cdn_cert",
            "indicator_ids": [wildcard_cdn_cert],
            "why_it_is_a_decoy": (
                "A single wildcard CDN certificate is presented by 48 domains spanning benign sites "
                "and all four scam clusters."
            ),
        },
        {
            "kind": "generic_analytics_tracking_id",
            "indicator_ids": [generic_analytics_trk],
            "why_it_is_a_decoy": (
                "TRK-0001 is embedded by a benign web agency across 18 legitimate sites and also "
                "appears on one Beta domain and one Delta domain."
            ),
        },
    ]

    def val(ind_id: str) -> str:
        return wb._by_id[ind_id]["value"]

    test_seeds = [
        # Alpha seeds (primary domain, tempting shared-kit/IP/CDN domain, UPI, phone)
        {
            "seed_value": val(campaign_artifacts["alpha"]["d0_id"]),
            "must_include": [
                campaign_artifacts["alpha"]["tier1"][0],
                campaign_artifacts["alpha"]["tier2"][0],
                campaign_artifacts["alpha"]["tier3"][0],
                campaign_artifacts["alpha"]["upis"][1],
                campaign_artifacts["alpha"]["upis"][2],
                campaign_artifacts["alpha"]["phones"][3],
            ],
            "must_exclude": [
                campaign_artifacts["gamma"]["d0_id"],
                campaign_artifacts["gamma"]["tier1"][1],
                lookalike_by_campaign["alpha"][0],
                benign_shared_domains[0],
                benign_cdn_domains[0],
            ],
        },
        {
            "seed_value": val(campaign_artifacts["alpha"]["tier1"][1]),
            "must_include": [
                campaign_artifacts["alpha"]["d0_id"],
                campaign_artifacts["alpha"]["tier2"][1],
                campaign_artifacts["alpha"]["tier3"][1],
                campaign_artifacts["alpha"]["upis"][2],
            ],
            "must_exclude": [
                campaign_artifacts["gamma"]["tier1"][1],
                campaign_artifacts["beta"]["tier1"][1],
                campaign_artifacts["delta"]["tier1"][1],
                benign_shared_domains[1],
                benign_cdn_domains[1],
            ],
        },
        {
            "seed_value": val(campaign_artifacts["alpha"]["upis"][1]),
            "must_include": [
                campaign_artifacts["alpha"]["d0_id"],
                campaign_artifacts["alpha"]["tier1"][0],
                campaign_artifacts["alpha"]["tier2"][0],
                campaign_artifacts["alpha"]["tier3"][0],
            ],
            "must_exclude": [
                campaign_artifacts["gamma"]["upis"][0],
                lookalike_by_campaign["alpha"][1],
                benign_shared_domains[2],
            ],
        },
        {
            "seed_value": val(campaign_artifacts["alpha"]["phones"][2]),
            "must_include": [
                campaign_artifacts["alpha"]["d0_id"],
                campaign_artifacts["alpha"]["tier2"][3],
                campaign_artifacts["alpha"]["tier3"][3],
                campaign_artifacts["alpha"]["upis"][2],
            ],
            "must_exclude": [
                campaign_artifacts["beta"]["phones"][0],
                campaign_artifacts["gamma"]["tier1"][2],
                benign_shared_domains[3],
            ],
        },
        # Beta seeds (primary domain, analytics-trap tempting domain, UPI)
        {
            "seed_value": val(campaign_artifacts["beta"]["d0_id"]),
            "must_include": [
                campaign_artifacts["beta"]["tier1"][0],
                campaign_artifacts["beta"]["tier2"][0],
                campaign_artifacts["beta"]["tier3"][0],
                campaign_artifacts["beta"]["upis"][1],
                campaign_artifacts["beta"]["upis"][2],
            ],
            "must_exclude": [
                campaign_artifacts["delta"]["tier1"][11],
                lookalike_by_campaign["beta"][0],
                benign_agency_domains[0],
                benign_shared_domains[40],
            ],
        },
        {
            "seed_value": val(campaign_artifacts["beta"]["tier1"][11]),
            "must_include": [
                campaign_artifacts["beta"]["d0_id"],
                campaign_artifacts["beta"]["tier2"][2],
                campaign_artifacts["beta"]["tier3"][2],
                campaign_artifacts["beta"]["upis"][2],
            ],
            "must_exclude": [
                campaign_artifacts["delta"]["tier1"][11],
                benign_agency_domains[1],
                benign_agency_domains[5],
                benign_shared_domains[41],
            ],
        },
        {
            "seed_value": val(campaign_artifacts["beta"]["upis"][1]),
            "must_include": [
                campaign_artifacts["beta"]["d0_id"],
                campaign_artifacts["beta"]["tier1"][0],
                campaign_artifacts["beta"]["tier2"][0],
                campaign_artifacts["beta"]["tier3"][0],
            ],
            "must_exclude": [
                campaign_artifacts["delta"]["upis"][1],
                lookalike_by_campaign["beta"][1],
                benign_agency_domains[2],
            ],
        },
        # Gamma seeds (primary domain, tempting shared-kit+CDN domain, phone)
        {
            "seed_value": val(campaign_artifacts["gamma"]["d0_id"]),
            "must_include": [
                campaign_artifacts["gamma"]["tier1"][0],
                campaign_artifacts["gamma"]["tier2"][0],
                campaign_artifacts["gamma"]["tier3"][0],
                campaign_artifacts["gamma"]["upis"][1],
                campaign_artifacts["gamma"]["upis"][2],
            ],
            "must_exclude": [
                campaign_artifacts["alpha"]["d0_id"],
                campaign_artifacts["alpha"]["tier1"][2],
                lookalike_by_campaign["gamma"][0],
                benign_cdn_domains[2],
            ],
        },
        {
            "seed_value": val(campaign_artifacts["gamma"]["tier1"][7]),
            "must_include": [
                campaign_artifacts["gamma"]["d0_id"],
                campaign_artifacts["gamma"]["tier2"][4],
                campaign_artifacts["gamma"]["tier3"][4],
                campaign_artifacts["gamma"]["upis"][2],
            ],
            "must_exclude": [
                campaign_artifacts["alpha"]["tier1"][7],
                campaign_artifacts["beta"]["tier1"][7],
                benign_cdn_domains[3],
                benign_shared_domains[80],
            ],
        },
        {
            "seed_value": val(campaign_artifacts["gamma"]["phones"][1]),
            "must_include": [
                campaign_artifacts["gamma"]["d0_id"],
                campaign_artifacts["gamma"]["tier2"][2],
                campaign_artifacts["gamma"]["tier3"][2],
                campaign_artifacts["gamma"]["upis"][2],
            ],
            "must_exclude": [
                campaign_artifacts["alpha"]["tier1"][1],
                lookalike_by_campaign["gamma"][1],
                benign_shared_domains[81],
            ],
        },
        # Delta seeds (primary domain, UPI, phone)
        {
            "seed_value": val(campaign_artifacts["delta"]["d0_id"]),
            "must_include": [
                campaign_artifacts["delta"]["tier1"][0],
                campaign_artifacts["delta"]["tier2"][0],
                campaign_artifacts["delta"]["tier3"][0],
                campaign_artifacts["delta"]["upis"][1],
                campaign_artifacts["delta"]["upis"][2],
            ],
            "must_exclude": [
                campaign_artifacts["beta"]["tier1"][11],
                lookalike_by_campaign["delta"][0],
                benign_agency_domains[3],
                benign_shared_domains[82],
            ],
        },
        {
            "seed_value": val(campaign_artifacts["delta"]["upis"][1]),
            "must_include": [
                campaign_artifacts["delta"]["d0_id"],
                campaign_artifacts["delta"]["tier1"][0],
                campaign_artifacts["delta"]["tier2"][0],
                campaign_artifacts["delta"]["tier3"][0],
            ],
            "must_exclude": [
                campaign_artifacts["beta"]["upis"][1],
                lookalike_by_campaign["delta"][1],
                benign_agency_domains[4],
            ],
        },
        {
            "seed_value": val(campaign_artifacts["delta"]["phones"][2]),
            "must_include": [
                campaign_artifacts["delta"]["d0_id"],
                campaign_artifacts["delta"]["tier2"][3],
                campaign_artifacts["delta"]["tier3"][3],
                campaign_artifacts["delta"]["upis"][2],
            ],
            "must_exclude": [
                campaign_artifacts["alpha"]["phones"][2],
                benign_agency_domains[6],
                benign_cdn_domains[4],
            ],
        },
    ]

    world_data = {
        "indicators": wb.indicators,
        "relationships": wb.relationships,
        "evidence": wb.evidence,
    }
    answer_key = {
        "campaigns": campaigns_answer,
        "decoys": decoys_answer,
        "test_seeds": test_seeds,
    }
    return world_data, answer_key


def write_json(path: Path, data: object) -> None:
    """Write deterministic formatted JSON with LF line endings."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate ScamScope synthetic world dataset.")
    parser.add_argument("--seed", type=int, default=42, help="Deterministic PRNG seed (default: 42)")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Root output directory containing world/ and evaluation/",
    )
    args = parser.parse_args()

    world_data, answer_key = build_world(args.seed)

    write_json(args.out_dir / "world" / "indicators.json", world_data["indicators"])
    write_json(args.out_dir / "world" / "relationships.json", world_data["relationships"])
    write_json(args.out_dir / "world" / "evidence.json", world_data["evidence"])
    write_json(args.out_dir / "evaluation" / "answer_key.json", answer_key)

    print(
        f"Generated seed={args.seed}: "
        f"{len(world_data['indicators'])} indicators, "
        f"{len(world_data['relationships'])} relationships, "
        f"{len(world_data['evidence'])} evidence records, "
        f"{len(answer_key['campaigns'])} hidden clusters, "
        f"{len(answer_key['test_seeds'])} test seeds."
    )


if __name__ == "__main__":
    main()
