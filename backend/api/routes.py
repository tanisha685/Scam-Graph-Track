"""FastAPI route definitions for ScamScope."""

from __future__ import annotations

from collections import Counter
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from backend.ai.narrator import build_replay
from backend.engine import config
from backend.engine.campaign_detector import detect_campaigns
from backend.engine.confidence import confidence_band, display_confidence
from backend.engine.pivot_engine import PivotEngine
from backend.reports.case_builder import build_case
from backend.reports.json_exporter import export_case_json
from backend.reports.pdf_generator import export_case_pdf
from backend.reports.takedown_drafts import build_takedown_drafts


router = APIRouter(prefix="/api")

_CACHED_ENGINE: PivotEngine | None = None


def init_engine() -> PivotEngine:
    """Initialize and cache the singleton PivotEngine."""
    global _CACHED_ENGINE
    if _CACHED_ENGINE is None:
        _CACHED_ENGINE = PivotEngine()
    return _CACHED_ENGINE


def get_engine(request: Request) -> PivotEngine:
    """Retrieve the cached engine from app state or module singleton."""
    eng = getattr(request.app.state, "engine", None)
    if eng is None:
        eng = init_engine()
        request.app.state.engine = eng
    return eng


class InvestigateRequest(BaseModel):
    seed: str = Field(..., min_length=1, description="Indicator value or ID")
    depth: int = Field(default=config.DEFAULT_DEPTH, ge=0, le=10)
    min_conf: float = Field(default=config.DEFAULT_MIN_CONF, ge=0.0, le=1.0)


def _lookup_edge_score(engine: PivotEngine, src: str, tgt: str, rel_type: str):
    src_type = engine.world.indicators_by_id[src]["type"]
    tgt_type = engine.world.indicators_by_id[tgt]["type"]
    if src_type == "domain" and tgt_type != "domain":
        return engine.scorer.domain_fp_scores[(src, tgt)]
    if tgt_type == "domain" and src_type != "domain":
        return engine.scorer.domain_fp_scores[(tgt, src)]
    pair = (src, tgt) if src < tgt else (tgt, src)
    return engine.scorer.direct_domain_scores[(pair[0], pair[1], rel_type)]


def _build_ui_graph(engine: PivotEngine, result: dict[str, object]) -> dict[str, object]:
    seed_info = result["seed"]
    seed_id = str(seed_info["id"])

    nodes: list[dict[str, object]] = [
        {
            "id": seed_id,
            "type": seed_info["type"],
            "value": seed_info["value"],
            "hop": 0,
            "is_seed": True,
            "display_confidence": display_confidence(1.0),
            "confidence_band": confidence_band(1.0),
        }
    ]
    discovered_ids: set[str] = {seed_id}

    for ind in result["indicators"]:
        iid = str(ind["id"])
        discovered_ids.add(iid)
        nodes.append(
            {
                "id": iid,
                "type": ind["type"],
                "value": ind["value"],
                "hop": ind["hop"],
                "is_seed": False,
                "display_confidence": ind["display_confidence"],
                "confidence_band": ind["confidence_band"],
            }
        )

    edges: list[dict[str, object]] = []
    suppressed_edges: list[dict[str, object]] = []

    for rel in engine.world.relationships:
        src = str(rel["source"])
        tgt = str(rel["target"])
        rel_type = str(rel["type"])
        in_src = src in discovered_ids
        in_tgt = tgt in discovered_ids
        if not (in_src or in_tgt):
            continue

        edge_score = _lookup_edge_score(engine, src, tgt, rel_type)
        entry = {
            "id": rel["id"],
            "source": src,
            "target": tgt,
            "relationship": rel_type,
            "strength": round(edge_score.strength, 6),
            "confidence_band": confidence_band(edge_score.strength),
            "evidence_ids": list(rel["evidence_ids"]),
            "reason": edge_score.reason,
        }
        if edge_score.suppressed:
            suppressed_edges.append(entry)
        elif in_src and in_tgt:
            edges.append(entry)

    return {
        "nodes": nodes,
        "edges": edges,
        "suppressed_edges": suppressed_edges,
    }


@router.get("/health")
def health(request: Request) -> dict[str, object]:
    eng = get_engine(request)
    return {
        "status": "ok",
        "indicators": len(eng.world.indicators_by_id),
        "relationships": len(eng.world.relationships),
        "evidence": len(eng.world.evidence_by_id),
    }


@router.get("/stats")
def stats(request: Request) -> dict[str, object]:
    eng = get_engine(request)
    ind_counts = Counter(ind["type"] for ind in eng.world.indicators_by_id.values())
    rel_counts = Counter(str(rel["type"]) for rel in eng.world.relationships)
    return {
        "total_indicators": len(eng.world.indicators_by_id),
        "total_relationships": len(eng.world.relationships),
        "total_evidence": len(eng.world.evidence_by_id),
        "indicators_by_type": dict(sorted(ind_counts.items())),
        "relationships_by_type": dict(sorted(rel_counts.items())),
    }


@router.get("/search")
def search(
    request: Request,
    q: str = Query(default="", description="Search substring over indicator values or IDs"),
    limit: int = Query(default=10, ge=1, le=100),
) -> dict[str, object]:
    eng = get_engine(request)
    query = q.strip().lower()
    if not query:
        items = sorted(eng.world.indicators_by_id.values(), key=lambda x: x["id"])[:limit]
        return {"query": q, "results": items}

    prefix_matches: list[dict[str, str]] = []
    substr_matches: list[dict[str, str]] = []
    for ind in eng.world.indicators_by_id.values():
        val_l = ind["value"].lower()
        id_l = ind["id"].lower()
        if val_l.startswith(query) or id_l.startswith(query):
            prefix_matches.append(ind)
        elif query in val_l or query in id_l:
            substr_matches.append(ind)

    prefix_matches.sort(key=lambda x: (x["value"], x["id"]))
    substr_matches.sort(key=lambda x: (x["value"], x["id"]))
    results = (prefix_matches + substr_matches)[:limit]
    return {"query": q, "results": results}


@router.get("/indicator/{indicator_id}")
def get_indicator(request: Request, indicator_id: str) -> dict[str, object]:
    eng = get_engine(request)
    ind = eng.world.indicators_by_id.get(indicator_id)
    if ind is None:
        raise HTTPException(status_code=404, detail=f"Indicator {indicator_id!r} not found.")

    direct_rels: list[dict[str, object]] = []
    for nbr_id in sorted(eng.world.graph.neighbors(indicator_id)):
        nbr = eng.world.indicators_by_id[nbr_id]
        for rel in eng.world.graph[indicator_id][nbr_id]["relationships"]:
            edge_score = _lookup_edge_score(eng, str(rel["source"]), str(rel["target"]), str(rel["type"]))
            direct_rels.append(
                {
                    "id": rel["id"],
                    "source": rel["source"],
                    "target": rel["target"],
                    "relationship": rel["type"],
                    "observed_at": rel["observed_at"],
                    "evidence_ids": list(rel["evidence_ids"]),
                    "peer": nbr,
                    "strength": round(edge_score.strength, 6),
                    "confidence_band": confidence_band(edge_score.strength),
                    "suppressed": edge_score.suppressed,
                    "reason": edge_score.reason,
                }
            )
    return {
        "indicator": ind,
        "relationships": direct_rels,
    }


@router.get("/evidence/{evidence_id}")
def get_evidence(request: Request, evidence_id: str) -> dict[str, object]:
    eng = get_engine(request)
    ev = eng.world.evidence_by_id.get(evidence_id)
    if ev is None:
        raise HTTPException(status_code=404, detail=f"Evidence record {evidence_id!r} not found.")
    return {"evidence": ev}


@router.post("/investigate")
def investigate(request: Request, body: InvestigateRequest) -> dict[str, object]:
    eng = get_engine(request)
    try:
        result = eng.pivot(body.seed, depth=body.depth, min_conf=body.min_conf)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    graph_obj = _build_ui_graph(eng, result)
    return {
        **result,
        "graph": graph_obj,
    }


@router.post("/replay")
def replay(request: Request, body: InvestigateRequest) -> dict[str, object]:
    eng = get_engine(request)
    try:
        result = eng.pivot(body.seed, depth=body.depth, min_conf=body.min_conf)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    graph_obj = _build_ui_graph(eng, result)
    steps = build_replay({**result, "graph": graph_obj})
    return {
        "seed": result["seed"],
        "steps": steps,
    }


@router.get("/campaigns")
def campaigns(request: Request) -> dict[str, object]:
    eng = get_engine(request)
    detected = getattr(request.app.state, "detected_campaigns", None)
    if detected is None:
        detected = detect_campaigns(eng)
        request.app.state.detected_campaigns = detected
    return {
        "campaigns": detected["campaigns"],
        "total_campaigns": len(detected["campaigns"]),
        "unclustered_count": len(detected["unclustered_ids"]),
    }


@router.post("/takedown-drafts")
def takedown_drafts(request: Request, body: InvestigateRequest) -> dict[str, object]:
    eng = get_engine(request)
    try:
        case = build_case(eng, body.seed, depth=body.depth, min_conf=body.min_conf)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    drafts = build_takedown_drafts(case)
    return {"drafts": drafts}


@router.post("/casefile")
def casefile(
    request: Request,
    body: InvestigateRequest,
    format: Literal["json", "pdf"] = Query(default="json"),
) -> Response:
    eng = get_engine(request)
    try:
        case = build_case(eng, body.seed, depth=body.depth, min_conf=body.min_conf)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    case_id = case["header"]["case_id"]
    if format == "json":
        payload = export_case_json(case)
        return Response(
            content=payload,
            media_type="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="scamscope-case-{case_id}.json"'
            },
        )

    payload = export_case_pdf(case)
    return Response(
        content=payload,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="scamscope-case-{case_id}.pdf"'
        },
    )
