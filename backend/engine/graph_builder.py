"""Loads world JSON files into a networkx graph and builds lookup indexes."""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import networkx as nx


DEFAULT_WORLD_DIR = Path(__file__).resolve().parent.parent.parent / "world"


@dataclass
class WorldGraph:
    """In-memory graph and lookup indexes built solely from world/ JSON files."""

    graph: nx.Graph
    indicators_by_id: dict[str, dict[str, str]]
    id_by_value: dict[str, str]
    evidence_by_id: dict[str, dict[str, object]]
    relationships: list[dict[str, object]]
    fingerprint_domains: dict[str, set[str]]
    domain_fingerprints: dict[str, dict[str, list[dict[str, object]]]]
    fingerprint_rels: dict[str, dict[str, list[dict[str, object]]]]
    direct_domain_rels: dict[tuple[str, str], list[dict[str, object]]]

    def resolve_seed(self, seed: str) -> dict[str, str]:
        """Resolve a seed by indicator ID or exact indicator value."""
        key = seed.strip()
        if not key:
            raise ValueError("Seed must be a non-empty indicator id or value.")
        if key in self.indicators_by_id:
            return self.indicators_by_id[key]
        if key in self.id_by_value:
            return self.indicators_by_id[self.id_by_value[key]]
        lowered = key.lower()
        for val, ind_id in self.id_by_value.items():
            if val.lower() == lowered:
                return self.indicators_by_id[ind_id]
        raise ValueError(
            f"Unknown seed {seed!r}. Provide a valid indicator id (e.g. 'dom_0001') "
            "or indicator value from the dataset."
        )


def load_world(world_dir: Path | str | None = None) -> WorldGraph:
    """Load world/indicators.json, relationships.json, and evidence.json into a WorldGraph."""
    base = Path(world_dir) if world_dir is not None else DEFAULT_WORLD_DIR
    indicators_raw = json.loads((base / "indicators.json").read_text(encoding="utf-8"))
    relationships_raw = json.loads((base / "relationships.json").read_text(encoding="utf-8"))
    evidence_raw = json.loads((base / "evidence.json").read_text(encoding="utf-8"))

    graph = nx.Graph()
    indicators_by_id: dict[str, dict[str, str]] = {}
    id_by_value: dict[str, str] = {}

    for ind in indicators_raw:
        ind_id = ind["id"]
        indicators_by_id[ind_id] = ind
        id_by_value[ind["value"]] = ind_id
        graph.add_node(ind_id, **ind)

    evidence_by_id: dict[str, dict[str, object]] = {ev["id"]: ev for ev in evidence_raw}

    fingerprint_domains: dict[str, set[str]] = defaultdict(set)
    domain_fingerprints: dict[str, dict[str, list[dict[str, object]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    fingerprint_rels: dict[str, dict[str, list[dict[str, object]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    direct_domain_rels: dict[tuple[str, str], list[dict[str, object]]] = defaultdict(list)

    for rel in relationships_raw:
        src = rel["source"]
        tgt = rel["target"]
        src_type = indicators_by_id[src]["type"]
        tgt_type = indicators_by_id[tgt]["type"]

        if graph.has_edge(src, tgt):
            graph[src][tgt]["relationships"].append(rel)
        else:
            graph.add_edge(src, tgt, relationships=[rel])

        if src_type == "domain" and tgt_type != "domain":
            fingerprint_domains[tgt].add(src)
            domain_fingerprints[src][tgt].append(rel)
            fingerprint_rels[tgt][src].append(rel)
        elif tgt_type == "domain" and src_type != "domain":
            fingerprint_domains[src].add(tgt)
            domain_fingerprints[tgt][src].append(rel)
            fingerprint_rels[src][tgt].append(rel)
        elif src_type == "domain" and tgt_type == "domain":
            pair = (src, tgt) if src < tgt else (tgt, src)
            direct_domain_rels[pair].append(rel)

    return WorldGraph(
        graph=graph,
        indicators_by_id=indicators_by_id,
        id_by_value=id_by_value,
        evidence_by_id=evidence_by_id,
        relationships=relationships_raw,
        fingerprint_domains=dict(fingerprint_domains),
        domain_fingerprints={d: dict(fps) for d, fps in domain_fingerprints.items()},
        fingerprint_rels={f: dict(doms) for f, doms in fingerprint_rels.items()},
        direct_domain_rels=dict(direct_domain_rels),
    )
