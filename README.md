# ScamScope

Synthetic scam-infrastructure graph investigation platform: deterministic world generator, pivot confidence engine, FastAPI backend, JSON/PDF case-file exporter, and Cytoscape graph explorer UI.

All indicators, relationships, evidence records, and timestamps are synthetic. Never use `evaluation/answer_key.json` inside application runtime code.

## Running the UI

### Production (Single Command, No Node Required)

`frontend/dist/` is pre-built and committed in this repository, so you only need Python 3.11+:

```bash
py -m pip install -r requirements.txt
py run.py
```

Open `http://localhost:8000` in your browser (FastAPI serves both `/api/*` and the built UI with SPA fallback).

### Development (Vite Dev Server + API Proxy)

Terminal 1 (API server on port `8000`):

```bash
py run.py
```

Terminal 2 (Vite dev server on port `5173`, proxying `/api` to `http://localhost:8000`):

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. To refresh the committed production bundle after frontend edits:

```bash
cd frontend
npm run build
```

## Running Tests & Offline Evaluation

```bash
py -m unittest discover -s tests -v
py evaluation/run_seed_tests.py
py scripts/validate_world.py
```
