# ScamScope Frontend

Interactive dark-mode infrastructure graph explorer built with Vite, React, Tailwind CSS, and `cytoscape`.

## Development

With the FastAPI backend running on port `8000` (`py run.py`):

```bash
cd frontend
npm install
npm run dev
```

Vite serves the dev UI at `http://localhost:5173` and proxies `/api/*` requests to `http://localhost:8000`.

## Production Build

```bash
cd frontend
npm run build
```

This writes static assets to `frontend/dist/`, which is committed to the repository so `py run.py` serves the finished UI directly at `http://localhost:8000` without requiring Node.js.
