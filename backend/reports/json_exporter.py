"""Deterministic JSON exporter for ScamScope case files."""

from __future__ import annotations

import json


def export_case_json(case: dict[str, object]) -> bytes:
    """Serialize a structured case object to deterministic UTF-8 JSON bytes."""
    return (json.dumps(case, indent=2) + "\n").encode("utf-8")
