# ScamScope: Scam Graph investigation tool

Give ScamScope one scam indicator (a domain, a UPI ID or a phone number) and it maps the operation behind it. Every link carries a plain-language reason, the evidence records behind it, and a confidence band. Shared hosting and other weak clues do not pull in unrelated sites. A one-click case file (PDF and JSON) is produced for an investigator.

All data is fictional (.example domains, documentation IP ranges, phone numbers +91-00000-NNNNN, UPI handles @examplebank). The tool maps infrastructure only, never people, and makes no live internet lookups.

## Quick start

Requires Python 3.11+. No Node is needed, because the built UI is committed in `frontend/dist`.

    py run.py

Open http://localhost:8000. API docs are at http://localhost:8000/docs.
(If packages are missing, run `py -m pip install -r requirements.txt` first.)

Try these seeds in the search bar:
- `traffic-check-01.example` (domain)
- `trafficdues@examplebank` (UPI)
- `+91-00000-42742` (phone)
- `highway-toll-19.example` (a domain on the wildcard certificate decoy)

## What is built

| Part | Status |
|---|---|
| World and separate answer key | Done |
| **Part A**: pivot engine | Done |
| **Part B**: campaign recovery with B-cubed F1 | Done |
| **Part C**: case file (PDF and JSON) | Done |
| Interactive graph explorer | Done |
| Investigation replay (step-by-step narration, rule-based, no LLM) | Done |
| Part D: Business Kundli | Not attempted |

## How the world was built

`scripts/generate_world.py` builds the world deterministically from a seed (`py scripts/generate_world.py --seed 42`).
- 478 indicators: 370 domains, 29 IPs, 17 certificate fingerprints, 18 emails, 16 phones, 12 UPI IDs, 9 tracking IDs, 7 kit IDs.
- 1,766 relationships and 1,950 evidence records.
- 4 hidden campaigns of about 73 indicators each, modelled on scams Indians face: a fake e-challan, a fake courier tracker, a fake KYC update and a fake task/job payout.
- 184 benign and decoy indicators.

The world files store observations only (which domain resolves to which IP, which page embeds which tracking ID). Confidence is never stored in the world. The engine computes it.

The answer key lives separately in `evaluation/answer_key.json`. Only the scripts in `evaluation/` read it, and a test fails if anything under `backend/` mentions it.

### Decoys (none are easy)
- **Shared hosting:** 3 IPs, each carrying 48 domains (40 benign, 2 from each campaign).
- **Wildcard certificate:** one certificate on 48 domains (32 benign, 4 per campaign).
- **Shared phishing kit:** KIT-901 is used by two different campaigns (alpha and gamma).
- **Generic tracking ID:** TRK-0001 sits on 20 domains, mostly benign, plus 2 scam domains.
- **Lookalike names:** 10 legitimate domains with names similar to scam domains.

Campaign domain names hint at their scenario, so the engine never reads name keywords.

See `docs/WORLD_DESIGN.md` and `docs/DATA_DICTIONARY.md` for details.

## How the pivot engine works (Part A)

Code is in `backend/engine/`. Every link gets a strength from four ingredients:
1. **Type prior.** Payment handles, phone numbers and kit IDs are strong (0.85 to 0.90); resolving to the same IP is weak (0.30); shared hosting and same registrar are very weak (0.05).
2. **Fanout penalty.** The more domains share a fingerprint, the less it proves, and infrastructure fingerprints (IP, certificate) are penalised harder than attribution fingerprints (UPI, phone).
3. **Bridge test.** A fingerprint shared by many domains is flagged as a bridge if those domains split into separate groups that no other independent evidence connects. This is what handles KIT-901 and TRK-0001. Its strength is multiplied by 0.4.
4. **Corroboration.** Independent fingerprint paths combine (noisy-OR); a single widely shared fingerprint is capped at 0.30.

Links below 0.15 are not followed. They are listed as "suppressed" with the reason. Displayed confidence is capped at 0.95 and shown as High (0.75 or more), Medium (0.50 to 0.75) or Low.

## Results

Measured on this world (see `evaluation/`):

| Check | Result |
|---|---|
| Seed tests (4 domain, 4 UPI/phone per campaign, 13 seeds) | 13/13 pass |
| Required indicators found (recall) | 57/57 |
| Decoys wrongly included | 0 |
| Precision of returned indicators | 871/871 |
| Time per seed | about 6 to 12 ms (limit: 10 s) |
| Campaign recovery, B-cubed F1 (campaign indicators only) | 1.00 |
| Campaign recovery, B-cubed F1 (all 478 indicators) | 1.00 |
| Unit and API tests | 35 pass |

Campaign recovery was also run on worlds generated from seeds 7, 99 and 2024 (not tuned on) and scored F1 = 1.00 on each. Two engine parameters (the IP and email fanout rates) were tuned once on seed 42; nothing was hard-coded.

Reproduce:

    py -m unittest discover tests
    py evaluation/run_seed_tests.py
    py evaluation/run_campaign_eval.py
    py scripts/validate_world.py

Written results: `evaluation/results/campaign_eval.md`.

## Case file (Part C)

One click in the UI, or `POST /api/casefile?format=pdf|json`. It contains:
- A plain-language summary and the three most important next steps on page 1.
- Indicators in three tiers: likely related (High), probable (Medium), weak or set aside.
- Evidence records and a timeline.
- "Who should act on what" grouped by registrar, hosting provider, bank risk desk, telecom operator and investigators. Shared hosting, wildcard certificates and bridge-flagged fingerprints are never targeted.
- Limitations.

Samples are in `samples/` (a domain, a UPI and a phone seed, each as PDF and JSON).

## Responsible use
- Infrastructure only. The tool never names, locates or profiles a person.
- No live lookups. The tool only reads the files in `world/`.
- Language is hedged ("likely", "unverified"). The case file never uses the words fraud, criminal or guilty, and a test checks this.
- Every link cites real evidence records. Nothing is invented.

## Limitations
- The world is synthetic, produced by one generator. A perfect score here shows the decoys are handled, not that real data would be as clean.
- Each email in the world belongs to a single campaign, which makes email links easier than they would be in practice.
- Confidence values are heuristic scores that rank links; they are not calibrated probabilities.
- Part D is not built. Takedown email drafts are not built.

## Repository layout

    backend/engine    pivot engine and campaign detector
    backend/api       FastAPI routes
    backend/ai        rule-based replay narrator
    backend/reports   case file builder, JSON and PDF
    frontend          React + Vite + Tailwind + Cytoscape (built in frontend/dist)
    world             fictional world files
    evaluation        answer key and evaluation scripts (the only readers of the key)
    scripts           generator, validator, samples, CLI
    tests             unit and API tests
    samples           example case files
    docs              world design and data dictionary

## Development

    cd frontend
    npm install
    npm run dev      # dev server on :5173, proxies /api to :8000
    npm run build    # refresh frontend/dist