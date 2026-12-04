# ScamScope Synthetic World Dataset

This directory contains the deterministic synthetic infrastructure graph for **ScamScope (Module 1)**. All records represent purely fictional infrastructure over a 90-day observation window (`2026-06-01T00:00:00Z` to `2026-08-30T00:00:00Z`) and contain only observed facts (`indicators.json`, `relationships.json`, `evidence.json`).

## How the World Was Built

The dataset is generated deterministically from a PRNG seed (`--seed 42` by default) by `scripts/generate_world.py`:

- **Fictional-only entities:** Domains use `.example`, IPs fall strictly inside RFC 5737 test-net ranges (`192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24`), phone numbers use `+91-00000-NNNNN`, UPI handles use `@examplebank`, and registration emails use `@mail.example`.
- **Temporal waves & multi-hop topology:** Four distinct scam infrastructure clusters register domains in three overlapping waves, retiring older domains while reusing certificates, phishing kits, tracking IDs, UPI handles, phone numbers, and registration emails across multi-hop pivot chains (`domain -> cert -> domain -> upi -> domain`).
- **Realistic noise & traps:** Benign sites, shared hosting IPs, a shared phishing kit reused across two independent clusters, legitimate lookalike domains sharing a registrar/ASN, a wildcard CDN certificate, and a web-agency analytics tracking ID are interleaved with the malicious clusters.
- **No ground-truth leakage:** `world/*.json` files record only observed facts and never include confidence scores, strength weights, or cluster/trap labels.

## Regenerating and Validating

From the repository root:

```bash
python scripts/generate_world.py --seed 42
python scripts/validate_world.py
```

(On Windows with the Python Launcher, substitute `py` for `python` if `python` is not on `PATH`.)

## Important Isolation Rule

> **`evaluation/answer_key.json` must NEVER be read by the application runtime.**
>
> `evaluation/answer_key.json` exists solely for offline evaluation and validation. The investigation application may read only `world/indicators.json`, `world/relationships.json`, and `world/evidence.json`.
