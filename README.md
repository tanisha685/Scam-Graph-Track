<div align="center">

# 🕸️ ScamScope

**Give it one scam indicator. Get the whole operation and a case file an investigator can act on.**

![Python](https://img.shields.io/badge/Python-3.11+-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688)
![React](https://img.shields.io/badge/React-Vite-61dafb)
![Data](https://img.shields.io/badge/data-100%25%20synthetic-orange)
![Tests](https://img.shields.io/badge/tests-passing-brightgreen)

[Quick start](#-quick-start) · [Demo](#-demo) · [What's built](#-whats-built) · [How it works](#-how-it-works) · [Results](#-results) · [Limitations](#-limitations)

</div>

---

## 🎬 Demo

> Video walkthrough (2 min):[ **VIDEO LINK HERE**](https://drive.google.com/file/d/1DjSXZYOU8za2HVWTKKslp36pflvVFuS-/view?usp=sharing)



| Graph explorer | Replay mode |
<img width="959" height="475" alt="Screenshot 2026-12-04 162505" src="https://github.com/user-attachments/assets/f5d55f9f-1e10-47d0-9d41-13f830f804e8" />

|:---:|:---:|<img width="506" height="305" alt="Screenshot 2026-12-04 162534" src="https://github.com/user-attachments/assets/3a0178d2-d8c7-4aae-8c7e-ec5d5090bbda" />
<img width="959" height="488" alt="Screenshot 2026-12-04 162525" src="https://github.com/user-attachments/assets/b1c261ab-dce2-458a-91e3-9d97a6ce583d" />


| **Campaigns** | **Case file (page 1)** |
<img width="725" height="444" alt="Screenshot 2026-12-04 162545" src="https://github.com/user-attachments/assets/cd1f815b-e2bb-4aeb-821a-5ab67b6c8b30" />
<img width="958" height="482" alt="Screenshot 2026-12-04 162556" src="https://github.com/user-attachments/assets/48164324-42ca-4336-97d8-5345721032c9" />



<details>
<summary><b>More screenshots</b> (click to expand)</summary>

| Evidence inspector | Draft takedown emails |
|:---:|:---:|
| ![Inspector](docs/images/inspector.png) | ![Takedown drafts](docs/images/takedown.png) |

</details>

---

## 🚀 Quick start

Requires **Python 3.11+**. No Node needed, because the built UI is committed in `frontend/dist`.

```
git clone https://github.com/<your-username>/scamscope.git
cd scamscope
py run.py
```

Open **http://localhost:8000** (API docs at `/docs`). `run.py` installs missing Python packages itself.

**Try these seeds** (type them in the search bar):

| Seed | Type | Why try it |
|---|---|---|
| `traffic-check-01.example` | domain | fake e-challan campaign |
| `trafficdues@examplebank` | UPI | strong payment fingerprint |
| `+91-00000-42742` | phone | pivot from a phone number |
| `highway-toll-19.example` | domain | sits on the wildcard-certificate decoy |

---

## ✅ What's built

| Part | What it does | Status |
|---|---|---|
| World + answer key | 478 fictional indicators, 4 hidden campaigns, 5 decoy patterns | ✅ |
| **Part A** Pivot engine | One seed in, connected indicators out, a reason and confidence per link | ✅ |
| **Part B** Campaign recovery | Groups all indicators into campaigns, scored with B-cubed F1 | ✅ |
| **Part C** Case file | Plain-language summary, evidence, timeline, who should act. PDF + JSON | ✅ |
| Graph explorer | Interactive map, filters, evidence inspector | ✅ |
| Replay | Step-by-step narration of the investigation (rule-based, no LLM) | ✅ |
| Campaigns page | Campaign cards in the UI, with "view in graph" | ✅ |
| Draft takedown emails | Marked DRAFT, placeholder addresses, never sent | ✅ |
| Part D Business Kundli | | ❌ not attempted |

---

## 🧠 How it works

<details>
<summary><b>The world and the decoys</b></summary>

`scripts/generate_world.py` builds the world deterministically from a seed (`py scripts/generate_world.py --seed 42`).

- 478 indicators: 370 domains, 29 IPs, 17 certificate fingerprints, 18 emails, 16 phones, 12 UPI IDs, 9 tracking IDs, 7 kit IDs
- 1,766 relationships and 1,950 evidence records
- 4 hidden campaigns of about 73 indicators each (fake e-challan, fake courier, fake KYC, fake task/job payout) plus 184 benign and decoy indicators

The world stores observations only. Confidence is never stored; the engine computes it. The answer key is separate in `evaluation/answer_key.json`, and a test fails if anything under `backend/` mentions it.

**Decoys:**
- **Shared hosting:** 3 IPs, each with 48 domains (40 benign, 2 per campaign)
- **Wildcard certificate:** one cert on 48 domains (32 benign, 4 per campaign)
- **Shared phishing kit:** KIT-901 is used by two campaigns (alpha and gamma)
- **Generic tracking ID:** TRK-0001 on 20 domains, mostly benign
- **Lookalike names:** 10 legitimate domains with similar names

Campaign domain names hint at their scenario, so the engine never reads name keywords. More in `docs/WORLD_DESIGN.md` and `docs/DATA_DICTIONARY.md`.
</details>

<details>
<summary><b>The pivot engine (Part A)</b></summary>

Code is in `backend/engine/`. Each link gets a strength from four ingredients:

1. **Type prior.** Payment handles, phones and kit IDs are strong (0.85 to 0.90). Resolving to the same IP is weak (0.30). Shared hosting and same registrar are very weak (0.05).
2. **Fanout penalty.** The more domains share a fingerprint, the less it proves. IP and certificate fingerprints are penalised harder than UPI or phone.
3. **Bridge test.** A widely shared fingerprint is flagged as a bridge if its domains split into groups that no other independent evidence connects. This handles KIT-901 and TRK-0001. Strength is multiplied by 0.4.
4. **Corroboration.** Independent paths combine (noisy-OR). A single widely shared fingerprint is capped at 0.30.

Links under 0.15 are not followed. They are listed as "suppressed" with the reason. Displayed confidence is capped at 0.95 and shown as High (0.75+), Medium (0.50 to 0.75) or Low.
</details>

<details>
<summary><b>Campaign recovery (Part B)</b></summary>

`backend/engine/campaign_detector.py` links domains only through strong, non-bridge attribution fingerprints (UPI, phone, kit, tracking ID, email). Connected groups become campaigns. IPs, certificates and other indicators join the campaign most of their strongly linked domains belong to. Ambiguous ones stay "unclustered".

`evaluation/run_campaign_eval.py` is the only script that reads the answer key. It scores B-cubed precision, recall and F1. Details are in `evaluation/results/campaign_eval.md`.
</details>

<details>
<summary><b>The case file (Part C)</b></summary>

One click in the UI, or `POST /api/casefile?format=pdf|json`:

- Page 1 stands alone: summary, three next steps, High/Medium/Low counts
- Indicators in three tiers with evidence records, plus a timeline
- "Who should act on what": registrar, bank risk desk, telecom operator, investigators. Shared hosting, wildcard certificates and bridge-flagged fingerprints are never targeted.
- Limitations section

Draft takedown emails: `POST /api/takedown-drafts` or the button in the UI. They are drafts with placeholder addresses and are never sent.

Samples are in `samples/`.
</details>

---

## 📊 Results

Measured on this world:

| Check | Result |
|---|---|
| Seed tests (13 seeds across 4 campaigns) | **13/13 pass** |
| Required indicators found (recall) | **57/57** |
| Decoys wrongly included | **0** |
| Precision of returned indicators | **871/871** |
| Time per seed | about 6 to 12 ms (limit 10 s) |
| Campaign recovery, B-cubed F1, campaign indicators | **1.00** |
| Campaign recovery, B-cubed F1, all 478 indicators | **1.00** |
| Unit and API tests | **NN pass** |

Campaign recovery also scored F1 = 1.00 on worlds generated from seeds 7, 99 and 2024. Two engine parameters (IP and email fanout rates) were tuned once on seed 42. Nothing was hard-coded.

<details>
<summary><b>Reproduce</b></summary>

```
py -m unittest discover tests
py evaluation/run_seed_tests.py
py evaluation/run_campaign_eval.py
py scripts/validate_world.py
```
</details>

---

## 🛡️ Responsible use

- **Infrastructure only.** The tool never names, locates or profiles a person.
- **No live lookups.** It reads only the files in `world/`.
- **Hedged language.** "Likely" and "unverified". The case file never uses the words fraud, criminal or guilty, and a test checks this.
- **Evidence for every link.** Nothing is invented.
- **Page content is data, not instructions.**

---

## ⚠️ Limitations

- The world is synthetic and comes from one generator. A perfect score here shows the decoys are handled, not that real data would be as clean.
- Each email in the world belongs to a single campaign, which makes email links easier than in practice.
- Confidence values are heuristic scores for ranking links, not calibrated probabilities.
- Not built: Part D (Business Kundli), dynamic data import, two-seed comparison.
- Takedown emails are drafts only. Nothing is ever sent.

---

## 📁 Repository layout

```
backend/engine    pivot engine and campaign detector
backend/api       FastAPI routes
backend/ai        rule-based replay narrator
backend/reports   case file builder, JSON/PDF, takedown drafts
frontend          React + Vite + Tailwind + Cytoscape (built in frontend/dist)
world             fictional world files
evaluation        answer key and evaluation scripts (the only readers of the key)
scripts           generator, validator, samples, CLI
tests             unit and API tests
samples           example case files
docs              world design and data dictionary
```

<details>
<summary><b>Frontend development</b></summary>

```
cd frontend
npm install
npm run dev      # dev server on :5173, proxies /api to :8000
npm run build    # refresh frontend/dist
```
</details>
