import { useEffect, useMemo, useRef, useState } from "react";
import cytoscape from "cytoscape";
import { BAND_META, INDICATOR_TYPES, TYPE_META } from "../constants/graphMeta";

const FINGERPRINT_LABEL_TYPES = new Set([
  "upi",
  "phone",
  "kit_id",
  "tracking_id",
  "cert_fingerprint",
  "email",
]);
const ZOOM_LABEL_THRESHOLD = 1.15;

function inferTypeFromId(id) {
  if (id.startsWith("dom_")) return "domain";
  if (id.startsWith("ip_")) return "ip";
  if (id.startsWith("upi_")) return "upi";
  if (id.startsWith("phn_")) return "phone";
  if (id.startsWith("cert_")) return "cert_fingerprint";
  if (id.startsWith("kit_")) return "kit_id";
  if (id.startsWith("trk_")) return "tracking_id";
  if (id.startsWith("eml_")) return "email";
  return "domain";
}

function shortLabel(node) {
  const val = String(node.value || node.id);
  const clipped = val.length > 26 ? `${val.slice(0, 23)}...` : val;
  return node.is_seed ? `[SEED] ${clipped}` : clipped;
}

function buildCoseLayout(randomize = false) {
  return {
    name: "cose",
    animate: false,
    randomize,
    idealEdgeLength: 150,
    nodeRepulsion: (node) => (node.data("type") === "domain" ? 14000 : 28000),
    edgeElasticity: 80,
    gravity: 0.25,
    numIter: 1500,
    initialTemp: 400,
    coolingFactor: 0.98,
    nodeOverlap: 24,
    componentSpacing: 120,
    padding: 40,
  };
}

export default function GraphCanvas({
  data,
  selectedItem,
  onSelectNode,
  onSelectEdge,
  replayState,
  reducedMotion,
  onReplayPlayToggle,
  onReplayPrev,
  onReplayNext,
  onReplaySpeedChange,
  onExitReplay,
}) {
  const containerRef = useRef(null);
  const cyRef = useRef(null);
  const filtersRef = useRef(null);

  const [enabledTypes, setEnabledTypes] = useState(() => new Set(INDICATOR_TYPES));
  const [bandFilter, setBandFilter] = useState("All");
  const [hideWeakEdges, setHideWeakEdges] = useState(false);
  const [showSuppressed, setShowSuppressed] = useState(false);
  const [graphSearch, setGraphSearch] = useState("");
  const [focusNodeId, setFocusNodeId] = useState(null);
  const [showLegend, setShowLegend] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [edgeTooltip, setEdgeTooltip] = useState(null);

  const effectiveShowSuppressed = showSuppressed || Boolean(replayState);

  const activeFilterCount =
    (bandFilter !== "All" ? 1 : 0) +
    (hideWeakEdges ? 1 : 0) +
    (showSuppressed ? 1 : 0) +
    (enabledTypes.size < INDICATOR_TYPES.length ? 1 : 0);

  useEffect(() => {
    const handleOutside = (e) => {
      if (filtersRef.current && !filtersRef.current.contains(e.target)) {
        setFiltersOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, []);

  const indicatorPathMap = useMemo(() => {
    const map = new Map();
    if (!data) return map;
    map.set(data.seed.id, [data.seed.id]);
    for (const ind of data.indicators || []) {
      map.set(ind.id, ind.path || []);
    }
    return map;
  }, [data]);

  const indicatorLookup = useMemo(() => {
    const map = new Map();
    if (!data) return map;
    map.set(data.seed.id, {
      ...data.seed,
      hop: 0,
      is_seed: true,
      display_confidence: 0.95,
      confidence_band: "High",
    });
    for (const ind of data.indicators || []) {
      map.set(ind.id, ind);
    }
    return map;
  }, [data]);

  useEffect(() => {
    setFocusNodeId(null);
    setGraphSearch("");
    setEdgeTooltip(null);
  }, [data]);

  // Build Cytoscape instance & elements when investigation graph or showSuppressed changes
  useEffect(() => {
    if (!containerRef.current || !data?.graph) return;

    if (cyRef.current) {
      cyRef.current.destroy();
      cyRef.current = null;
    }

    const nodes = data.graph.nodes || [];
    const activeEdges = data.graph.edges || [];
    const suppressedEdges = data.graph.suppressed_edges || [];

    const existingNodeIds = new Set(nodes.map((n) => n.id));
    const elements = [];

    for (const n of nodes) {
      const tMeta = TYPE_META[n.type] || TYPE_META.domain;
      const conf = Number(n.display_confidence ?? 0.5);
      const size = n.is_seed ? 58 : Math.round(28 + conf * 24);
      const showLabelByDefault = Boolean(n.is_seed || FINGERPRINT_LABEL_TYPES.has(n.type));
      elements.push({
        data: {
          ...n,
          label: shortLabel(n),
          shape: tMeta.shape,
          color: tMeta.color,
          size,
          showLabelByDefault,
          isSuppressedHub: false,
        },
      });
    }

    for (const e of activeEdges) {
      const bMeta = BAND_META[e.confidence_band] || BAND_META.Medium;
      elements.push({
        data: {
          ...e,
          edgeKind: "active",
          label: e.confidence_band,
          edgeColor: bMeta.edgeColor,
          lineStyle: bMeta.lineStyle,
          width: bMeta.width,
          isSuppressed: false,
        },
      });
    }

    if (effectiveShowSuppressed) {
      const stubIds = new Set();
      for (const se of suppressedEdges) {
        for (const endId of [se.source, se.target]) {
          if (!existingNodeIds.has(endId) && !stubIds.has(endId)) {
            stubIds.add(endId);
            const t = inferTypeFromId(endId);
            const tMeta = TYPE_META[t] || TYPE_META.domain;
            elements.push({
              data: {
                id: endId,
                type: t,
                value: endId,
                hop: -1,
                is_seed: false,
                display_confidence: 0.1,
                confidence_band: "Low",
                label: `${endId} (ignored hub)`,
                shape: tMeta.shape,
                color: "#64748b",
                size: 26,
                showLabelByDefault: false,
                isSuppressedHub: true,
              },
            });
          }
        }
        elements.push({
          data: {
            ...se,
            id: `supp_${se.id}`,
            rawId: se.id,
            edgeKind: "suppressed",
            label: "ignored: weak or shared infrastructure",
            edgeColor: "#64748b",
            lineStyle: "dashed",
            width: 1.5,
            isSuppressed: true,
          },
        });
      }
    }

    const cy = cytoscape({
      container: containerRef.current,
      elements,
      style: [
        {
          selector: "node",
          style: {
            shape: "data(shape)",
            "background-color": "data(color)",
            width: "data(size)",
            height: "data(size)",
            label: "",
            color: "#e2e8f0",
            "font-size": 10,
            "font-weight": 500,
            "text-valign": "bottom",
            "text-margin-y": 5,
            "text-background-color": "#020617",
            "text-background-opacity": 0.82,
            "text-background-padding": "2px",
            "border-width": 1.5,
            "border-color": "#0f172a",
          },
        },
        {
          selector:
            "node[?showLabelByDefault], node.hovered, node:selected, node.zoom-label, node.search-match, node.path-highlight",
          style: {
            label: "data(label)",
          },
        },
        {
          selector: "node[?is_seed]",
          style: {
            "border-width": 4,
            "border-color": "#f8fafc",
            "outline-width": 3,
            "outline-color": "#22d3ee",
            "font-weight": 700,
            "font-size": 11,
            color: "#ffffff",
            "z-index": 30,
          },
        },
        {
          selector: "node[?isSuppressedHub]",
          style: {
            "border-style": "dashed",
            "border-width": 2,
            "border-color": "#94a3b8",
            opacity: 0.75,
          },
        },
        {
          selector: "edge",
          style: {
            width: "data(width)",
            "line-color": "data(edgeColor)",
            "line-style": "data(lineStyle)",
            "target-arrow-shape": "none",
            "curve-style": "bezier",
            opacity: 0.78,
            label: "",
            "font-size": 8,
            color: "#cbd5e1",
            "text-background-color": "#020617",
            "text-background-opacity": 0.85,
            "text-background-padding": "2px",
          },
        },
        {
          selector: "edge[?isSuppressed]",
          style: {
            opacity: 0.65,
            label: "data(label)",
            "font-size": 8,
            color: "#94a3b8",
          },
        },
        {
          selector: "node.path-highlight",
          style: {
            "border-width": 4,
            "border-color": "#f59e0b",
            "outline-width": 3,
            "outline-color": "#fde68a",
            "z-index": 20,
          },
        },
        {
          selector: "edge.path-highlight",
          style: {
            width: 4.5,
            "line-color": "#f59e0b",
            opacity: 1,
            "z-index": 20,
          },
        },
        {
          selector: "node.search-match",
          style: {
            "border-width": 4,
            "border-color": "#22d3ee",
            "outline-width": 4,
            "outline-color": "#67e8f9",
          },
        },
        {
          selector: "node:selected",
          style: {
            "border-width": 4,
            "border-color": "#ffffff",
            "outline-width": 3,
            "outline-color": "#38bdf8",
          },
        },
        {
          selector: "edge:selected",
          style: {
            width: 4.5,
            "line-color": "#38bdf8",
            opacity: 1,
          },
        },
        {
          selector: ".dimmed",
          style: {
            opacity: 0.14,
          },
        },
        {
          selector: ".filtered-out, .replay-hidden",
          style: {
            display: "none",
          },
        },
        {
          selector: "node.replay-new",
          style: {
            "border-width": 4,
            "border-color": "#22d3ee",
            "outline-width": 3,
            "outline-color": "#a5f3fc",
            "z-index": 25,
          },
        },
        {
          selector: "edge.replay-new",
          style: {
            width: 4,
            "line-color": "#22d3ee",
            opacity: 1,
            "z-index": 25,
          },
        },
      ],
      layout: buildCoseLayout(false),
      wheelSensitivity: 0.25,
    });

    let zoomedInState = cy.zoom() >= ZOOM_LABEL_THRESHOLD;
    if (zoomedInState) {
      cy.nodes().addClass("zoom-label");
    }

    cy.on("zoom", () => {
      const nextZoomed = cy.zoom() >= ZOOM_LABEL_THRESHOLD;
      if (nextZoomed !== zoomedInState) {
        zoomedInState = nextZoomed;
        if (nextZoomed) {
          cy.nodes().addClass("zoom-label");
        } else {
          cy.nodes().removeClass("zoom-label");
        }
      }
    });

    cy.on("mouseover", "node", (evt) => {
      evt.target.addClass("hovered");
    });
    cy.on("mouseout", "node", (evt) => {
      evt.target.removeClass("hovered");
    });

    const updateTooltipFromEvent = (evt) => {
      const d = evt.target.data();
      const pos = evt.renderedPosition || { x: 20, y: 20 };
      setEdgeTooltip({
        x: pos.x + 14,
        y: pos.y + 14,
        relationship: d.relationship,
        band: d.confidence_band,
        strength: d.strength,
        isSuppressed: Boolean(d.isSuppressed),
      });
    };

    cy.on("mouseover", "edge", updateTooltipFromEvent);
    cy.on("mousemove", "edge", updateTooltipFromEvent);
    cy.on("mouseout", "edge", () => setEdgeTooltip(null));

    cy.on("tap", "node", (evt) => {
      onSelectNode(evt.target.data());
    });
    cy.on("tap", "edge", (evt) => {
      onSelectEdge(evt.target.data());
    });

    cyRef.current = cy;
    return () => {
      cy.destroy();
      cyRef.current = null;
    };
  }, [data, effectiveShowSuppressed]);

  // Apply filters, search highlights, focus neighbourhood, replay visibility, and path highlight
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;

    const newlyRevealed = [];

    cy.batch(() => {
      cy.elements().removeClass(
        "filtered-out dimmed path-highlight search-match replay-hidden replay-new"
      );
      cy.elements().stop(true, true);
      cy.elements().removeStyle("opacity");

      if (replayState && replayState.steps?.length > 0) {
        const idx = Math.min(replayState.stepIndex, replayState.steps.length - 1);
        const cumNodes = new Set();
        const cumEdges = new Set();
        const cumSuppressed = new Set();

        for (let i = 0; i <= idx; i += 1) {
          const st = replayState.steps[i];
          for (const nid of st.node_ids || []) cumNodes.add(nid);
          for (const eid of st.edge_ids || []) cumEdges.add(eid);
          for (const seid of st.suppressed_edge_ids || []) cumSuppressed.add(`supp_${seid}`);
        }

        const curStep = replayState.steps[idx];
        const newNodes = new Set(curStep.node_ids || []);
        const newEdges = new Set(curStep.edge_ids || []);
        const newSuppressed = new Set(
          (curStep.suppressed_edge_ids || []).map((seid) => `supp_${seid}`)
        );

        // Allow suppressed hub endpoint nodes when their suppressed edge is revealed
        const visibleSuppressedHubs = new Set();
        if (cumSuppressed.size > 0) {
          cy.edges().forEach((edge) => {
            if (cumSuppressed.has(edge.id())) {
              visibleSuppressedHubs.add(edge.source().id());
              visibleSuppressedHubs.add(edge.target().id());
            }
          });
        }

        cy.nodes().forEach((node) => {
          const nid = node.id();
          if (!cumNodes.has(nid) && !visibleSuppressedHubs.has(nid)) {
            node.addClass("replay-hidden");
            return;
          }
          if (newNodes.has(nid)) {
            node.addClass("replay-new");
            newlyRevealed.push(node);
          }
        });

        cy.edges().forEach((edge) => {
          const eid = edge.id();
          const isSupp = Boolean(edge.data("isSuppressed"));
          const allowed = isSupp ? cumSuppressed.has(eid) : cumEdges.has(eid);
          if (!allowed) {
            edge.addClass("replay-hidden");
            return;
          }
          if (newEdges.has(eid) || newSuppressed.has(eid)) {
            edge.addClass("replay-new");
            newlyRevealed.push(edge);
          }
        });
      } else {
        cy.nodes().forEach((node) => {
          const d = node.data();
          if (d.is_seed) return;
          const typeAllowed = enabledTypes.has(d.type);
          const bandAllowed =
            d.isSuppressedHub || bandFilter === "All" || d.confidence_band === bandFilter;
          if (!typeAllowed || !bandAllowed) {
            node.addClass("filtered-out");
          }
        });

        cy.edges().forEach((edge) => {
          const d = edge.data();
          if (edge.source().hasClass("filtered-out") || edge.target().hasClass("filtered-out")) {
            edge.addClass("filtered-out");
            return;
          }
          if (hideWeakEdges && !d.isSuppressed && d.confidence_band === "Low") {
            edge.addClass("filtered-out");
          }
        });
      }

      if (focusNodeId) {
        const targetNode = cy.getElementById(focusNodeId);
        if (targetNode && targetNode.length > 0) {
          const hood = targetNode.closedNeighborhood();
          cy.elements().not(hood).addClass("dimmed");
        }
      }

      const q = graphSearch.trim().toLowerCase();
      if (q) {
        const matchingNodes = cy.nodes().filter((n) => {
          const d = n.data();
          return (
            String(d.value || "").toLowerCase().includes(q) ||
            String(d.id || "").toLowerCase().includes(q)
          );
        });
        matchingNodes.addClass("search-match");
        if (!focusNodeId && matchingNodes.length > 0) {
          cy.nodes().not(matchingNodes).addClass("dimmed");
          cy.edges().addClass("dimmed");
        }
      }

      if (selectedItem?.kind === "node") {
        const pathArr = indicatorPathMap.get(selectedItem.data.id) || [];
        if (pathArr.length > 0) {
          for (const nid of pathArr) {
            cy.getElementById(nid).addClass("path-highlight");
          }
          for (let i = 0; i < pathArr.length - 1; i += 1) {
            const u = pathArr[i];
            const v = pathArr[i + 1];
            cy.edges()
              .filter(
                (edge) =>
                  !edge.data("isSuppressed") &&
                  ((edge.data("source") === u && edge.data("target") === v) ||
                    (edge.data("source") === v && edge.data("target") === u))
              )
              .addClass("path-highlight");
          }
        }
      }
    });

    if (replayState && !reducedMotion && newlyRevealed.length > 0) {
      for (const el of newlyRevealed) {
        const targetOpacity = el.isEdge() && el.data("isSuppressed") ? 0.65 : 1;
        el.style("opacity", 0.05);
        el.animate(
          { style: { opacity: targetOpacity } },
          {
            duration: 280,
            complete: () => el.removeStyle("opacity"),
          }
        );
      }
    }
  }, [
    enabledTypes,
    bandFilter,
    hideWeakEdges,
    graphSearch,
    focusNodeId,
    selectedItem,
    indicatorPathMap,
    effectiveShowSuppressed,
    replayState,
    reducedMotion,
    data,
  ]);

  const toggleType = (typeKey) => {
    setEnabledTypes((prev) => {
      const next = new Set(prev);
      if (next.has(typeKey)) next.delete(typeKey);
      else next.add(typeKey);
      return next;
    });
  };

  const resetFilters = () => {
    setEnabledTypes(new Set(INDICATOR_TYPES));
    setBandFilter("All");
    setHideWeakEdges(false);
    setShowSuppressed(false);
  };

  const handleFit = () => {
    cyRef.current?.fit(undefined, 40);
  };

  const handleRelayout = () => {
    cyRef.current?.layout(buildCoseLayout(true)).run();
  };

  const selectedNodeId = selectedItem?.kind === "node" ? selectedItem.data.id : null;
  const selectedPath = selectedNodeId ? indicatorPathMap.get(selectedNodeId) || [] : [];

  return (
    <div className="flex-1 flex flex-col min-w-0 min-h-[60vh] bg-slate-950 overflow-hidden">
      {/* Compact single-row toolbar */}
      <div className="shrink-0 border-b border-slate-800 bg-slate-900/50 px-4 py-2 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <button
            type="button"
            onClick={handleFit}
            className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200 cursor-pointer whitespace-nowrap"
          >
            Fit
          </button>
          <button
            type="button"
            onClick={handleRelayout}
            className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200 cursor-pointer whitespace-nowrap"
          >
            Re-run layout
          </button>
          <button
            type="button"
            disabled={!selectedNodeId}
            onClick={() => selectedNodeId && setFocusNodeId(selectedNodeId)}
            className="px-2.5 py-1 rounded bg-cyan-950 hover:bg-cyan-900 disabled:opacity-40 border border-cyan-700 text-xs font-medium text-cyan-200 cursor-pointer whitespace-nowrap"
          >
            Focus
          </button>
          {focusNodeId && (
            <button
              type="button"
              onClick={() => setFocusNodeId(null)}
              className="px-2.5 py-1 rounded bg-amber-950 hover:bg-amber-900 border border-amber-600 text-xs font-medium text-amber-200 cursor-pointer whitespace-nowrap"
            >
              Reset focus
            </button>
          )}
          <input
            type="text"
            value={graphSearch}
            onChange={(e) => setGraphSearch(e.target.value)}
            placeholder="Highlight nodes..."
            aria-label="Highlight matching nodes"
            className="w-44 rounded bg-slate-950 border border-slate-700 px-2.5 py-1 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-cyan-400"
          />
        </div>

        {/* Filters Popover */}
        <div className="relative shrink-0" ref={filtersRef}>
          <button
            type="button"
            onClick={() => setFiltersOpen((o) => !o)}
            aria-expanded={filtersOpen}
            className={`px-3 py-1 rounded border text-xs font-medium flex items-center gap-1.5 cursor-pointer ${
              activeFilterCount > 0
                ? "bg-cyan-950 border-cyan-500 text-cyan-200"
                : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-200"
            }`}
          >
            <span>Filters</span>
            {activeFilterCount > 0 && (
              <span className="px-1.5 py-0.2 rounded-full bg-cyan-500 text-slate-950 font-bold text-[11px]">
                {activeFilterCount}
              </span>
            )}
          </button>

          {filtersOpen && (
            <div className="absolute right-0 mt-1.5 w-80 z-40 rounded-lg border border-slate-700 bg-slate-900 shadow-2xl p-3.5 text-xs space-y-3">
              <div className="flex items-center justify-between border-b border-slate-800 pb-2">
                <span className="font-semibold text-slate-100">Graph Filters</span>
                <button
                  type="button"
                  onClick={resetFilters}
                  className="text-cyan-300 hover:text-cyan-200 underline cursor-pointer"
                >
                  Reset all
                </button>
              </div>

              <div className="space-y-1">
                <label htmlFor="band-filter" className="block text-slate-300 font-medium">
                  Confidence band
                </label>
                <select
                  id="band-filter"
                  value={bandFilter}
                  onChange={(e) => setBandFilter(e.target.value)}
                  className="w-full rounded bg-slate-950 border border-slate-700 px-2.5 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-cyan-400"
                >
                  <option value="All">All confidence bands</option>
                  <option value="High">High only</option>
                  <option value="Medium">Medium only</option>
                  <option value="Low">Low only</option>
                </select>
              </div>

              <div className="space-y-1.5">
                <label className="flex items-center gap-2 text-slate-200 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={hideWeakEdges}
                    onChange={(e) => setHideWeakEdges(e.target.checked)}
                    className="accent-cyan-400"
                  />
                  Hide weak relationships
                </label>
                <label className="flex items-center gap-2 text-slate-200 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={showSuppressed}
                    onChange={(e) => setShowSuppressed(e.target.checked)}
                    className="accent-amber-400"
                  />
                  Show suppressed edges ({data?.graph?.suppressed_edges?.length || 0})
                </label>
              </div>

              <div className="space-y-1.5 border-t border-slate-800 pt-2">
                <div className="text-slate-300 font-medium">Indicator types</div>
                <div className="grid grid-cols-2 gap-1.5">
                  {INDICATOR_TYPES.map((t) => {
                    const meta = TYPE_META[t];
                    return (
                      <label
                        key={t}
                        className="flex items-center gap-1.5 px-2 py-1 rounded bg-slate-950/70 border border-slate-800 text-slate-200 cursor-pointer select-none"
                      >
                        <input
                          type="checkbox"
                          checked={enabledTypes.has(t)}
                          onChange={() => toggleType(t)}
                          className="accent-cyan-400"
                        />
                        <span
                          className="h-2.5 w-2.5 rounded-full shrink-0"
                          style={{ backgroundColor: meta.color }}
                        />
                        <span className="truncate">{meta.label}</span>
                      </label>
                    );
                  })}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Graph Canvas & Floating Overlays */}
      <div className="relative flex-1 min-h-0">
        <div ref={containerRef} className="w-full h-full" />

        {/* Replay controls & narration card overlaid on the graph */}
        {replayState && replayState.steps?.length > 0 && (() => {
          const total = replayState.steps.length;
          const idx = Math.min(replayState.stepIndex, total - 1);
          const cur = replayState.steps[idx];
          return (
            <div className="absolute top-2.5 right-2.5 z-20 w-[430px] max-w-[calc(100%-1.5rem)] rounded-lg border border-cyan-500/60 bg-slate-900/95 backdrop-blur p-3 shadow-2xl space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={onReplayPrev}
                    disabled={idx === 0}
                    className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 disabled:opacity-40 border border-slate-700 text-xs text-slate-200 cursor-pointer"
                  >
                    Previous
                  </button>
                  <button
                    type="button"
                    onClick={onReplayPlayToggle}
                    className="px-2.5 py-1 rounded bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold text-xs cursor-pointer"
                  >
                    {replayState.playing ? "Pause" : "Play"}
                  </button>
                  <button
                    type="button"
                    onClick={onReplayNext}
                    disabled={idx >= total - 1}
                    className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 disabled:opacity-40 border border-slate-700 text-xs text-slate-200 cursor-pointer"
                  >
                    Next
                  </button>
                </div>

                <div className="flex items-center gap-2 text-xs">
                  <span className="font-semibold text-cyan-200">
                    Step {idx + 1} of {total}
                  </span>
                  <select
                    aria-label="Replay speed"
                    value={replayState.speedMs}
                    onChange={(e) => onReplaySpeedChange(Number(e.target.value))}
                    className="rounded bg-slate-950 border border-slate-700 px-1.5 py-0.5 text-xs text-slate-200"
                  >
                    <option value={2400}>0.5x</option>
                    <option value={1600}>1x</option>
                    <option value={800}>2x</option>
                  </select>
                  <button
                    type="button"
                    onClick={onExitReplay}
                    className="px-2 py-1 rounded bg-rose-950/70 hover:bg-rose-900 border border-rose-700 text-rose-200 text-xs font-medium cursor-pointer"
                  >
                    Exit replay
                  </button>
                </div>
              </div>

              <div className="space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-sm font-semibold text-slate-100">{cur.title}</h3>
                  <div className="flex items-center gap-1.5 text-[11px] text-slate-400">
                    {cur.node_ids.length > 0 && <span>+{cur.node_ids.length} nodes</span>}
                    {cur.edge_ids.length > 0 && <span>+{cur.edge_ids.length} edges</span>}
                    {cur.suppressed_edge_ids.length > 0 && (
                      <span>{cur.suppressed_edge_ids.length} suppressed</span>
                    )}
                  </div>
                </div>
                <p className="text-xs text-slate-200 leading-relaxed">{cur.narrative}</p>
              </div>
            </div>
          );
        })()}

        {/* Seed-to-node path floating overlay */}
        {selectedPath.length > 1 && (
          <div className="absolute top-2.5 left-2.5 z-10 max-w-[calc(100%-1.5rem)] rounded-md border border-amber-600/60 bg-slate-900/90 backdrop-blur px-3 py-1.5 text-xs text-amber-200 shadow-lg flex flex-wrap items-center gap-1">
            <span className="font-semibold text-amber-300 mr-1">Path:</span>
            {selectedPath.map((pid, idx) => (
              <span key={`${pid}-${idx}`} className="font-mono">
                {indicatorLookup.get(pid)?.value || pid}
                {idx < selectedPath.length - 1 ? " -> " : ""}
              </span>
            ))}
          </div>
        )}

        {/* Edge hover tooltip */}
        {edgeTooltip && (
          <div
            className="pointer-events-none absolute z-20 rounded-md border border-slate-600 bg-slate-900/95 px-2.5 py-1.5 text-xs shadow-xl space-y-0.5"
            style={{ left: edgeTooltip.x, top: edgeTooltip.y }}
          >
            <div className="font-mono text-cyan-300 font-semibold">
              {edgeTooltip.relationship}
            </div>
            <div className="text-slate-200">
              {edgeTooltip.isSuppressed ? (
                <span>Ignored as weak evidence</span>
              ) : (
                <span>
                  Confidence:{" "}
                  <strong>{edgeTooltip.band}</strong>{" "}
                  <span className="text-slate-400">
                    ({Number(edgeTooltip.strength).toFixed(2)})
                  </span>
                </span>
              )}
            </div>
          </div>
        )}

        {/* Collapsible Legend card (collapsed by default) */}
        <div className="absolute bottom-2.5 left-2.5 z-10">
          {!showLegend ? (
            <button
              type="button"
              onClick={() => setShowLegend(true)}
              className="px-2.5 py-1 rounded-md border border-slate-700 bg-slate-900/90 hover:bg-slate-800 text-xs font-medium text-slate-200 shadow-lg cursor-pointer"
            >
              Legend
            </button>
          ) : (
            <div className="rounded-lg border border-slate-700 bg-slate-900/95 backdrop-blur px-3 py-2.5 text-xs space-y-2 max-w-sm shadow-2xl">
              <div className="flex items-center justify-between gap-4">
                <span className="font-semibold text-slate-200">
                  Legend (Shape, Colour &amp; Line Style)
                </span>
                <button
                  type="button"
                  onClick={() => setShowLegend(false)}
                  className="text-slate-400 hover:text-slate-200 text-xs cursor-pointer"
                >
                  Close
                </button>
              </div>
              <div className="grid grid-cols-4 gap-x-2.5 gap-y-1 text-slate-300">
                {INDICATOR_TYPES.map((t) => {
                  const m = TYPE_META[t];
                  return (
                    <div key={t} className="flex items-center gap-1.5">
                      <span
                        className="h-2.5 w-2.5 rounded-sm shrink-0"
                        style={{ backgroundColor: m.color }}
                      />
                      <span className="truncate" title={`${m.label} (${m.shape})`}>
                        {m.label}
                      </span>
                    </div>
                  );
                })}
              </div>
              <div className="border-t border-slate-800 pt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-slate-300">
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-5 border-t-[3.5px] border-emerald-400 inline-block" /> High (solid thick)
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-5 border-t-[1.8px] border-amber-400 inline-block" /> Medium (solid thin)
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-5 border-t-[2px] border-dotted border-slate-400 inline-block" /> Low (dotted)
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-5 border-t-[2px] border-dashed border-slate-500 inline-block" /> Suppressed (dashed)
                </span>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
