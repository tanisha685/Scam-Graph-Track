#!/usr/bin/env python3
"""One-command launcher for ScamScope API (and built frontend if present)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import uvicorn


ROOT_DIR = Path(__file__).resolve().parent
WORLD_DIR = ROOT_DIR / "world"
REQUIRED_WORLD_FILES = (
    WORLD_DIR / "indicators.json",
    WORLD_DIR / "relationships.json",
    WORLD_DIR / "evidence.json",
)


def ensure_world_exists() -> None:
    """Regenerate world/ with seed 42 only if any required world file is missing."""
    if all(p.is_file() for p in REQUIRED_WORLD_FILES):
        return
    print("world/ files missing; generating synthetic dataset with --seed 42...")
    subprocess.run(
        [sys.executable, str(ROOT_DIR / "scripts" / "generate_world.py"), "--seed", "42"],
        check=True,
    )


def main() -> None:
    ensure_world_exists()
    host = "127.0.0.1"
    port = 8000
    frontend_dist = ROOT_DIR / "frontend" / "dist"
    print(f"Starting ScamScope at http://localhost:{port} (docs: http://localhost:{port}/docs)")
    if frontend_dist.is_dir():
        print(f"Serving built frontend from {frontend_dist}")
    uvicorn.run("backend.main:app", host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
