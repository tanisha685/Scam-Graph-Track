import { useEffect, useMemo, useRef, useState } from "react";
import cytoscape from "cytoscape";
import { BAND_META, INDICATOR_TYPES, TYPE_META } from "../constants/graphMeta";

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
  const clipped = val.length > 24 ? `${val.slice(0, 21)}...` : val;
  return node.is_seed ? `[SEED] ${clipped}` : clipped;
}

export default function GraphCanvas({
  data,
  selectedItem,
  onSelectNode,
  onSelectEdge,
}) {
  const containerRef = useRef(null);
  const cyRef = useRef(null);

  const [enabledTypes, setEnabledTypes] = useState(() => new Set(INDICATOR_TYPES));
  const [bandFilter, setBandFilter] = useState("All");
  const [hideWeakEdges, setHideWeakEdges] = useState(false);
  const [showSuppressed, setShowSuppressed] = useState(false);
  const [graphSearch, setGraphSearch] = useState("");
  const [focusNodeId, setFocusNodeId] = useState(null);
  const [showLegend, setShowLegend] = useState(true);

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
    map.set(data.seed.id, { ...data.seed, hop: 0, is_seed: true, display_confidence: 0.95, confidence_band: "High" });
    for (const ind of data.indicators || []) {
      map.set(ind.id, ind);
    }
    return map;
  }, [data]);

  // Reset focus whenever new investigation data arrives
  useEffect(() => {
    setFocusNodeId(null);
    setGraphSearch("");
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
      elements.push({
        data: {
          ...n,
          label: shortLabel(n),
          shape: tMeta.shape,
          color: tMeta.color,
          size,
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

    if (showSuppressed) {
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
            label: "data(label)",
            color: "#e2e8f0",
            "font-size": 10,
            "font-weight": 500,
            "text-valign": "bottom",
            "text-margin-y": 5,
            "text-background-color": "#020617",
            "text-background-opacity": 0.78,
            "text-background-padding": "2px",
            "border-width": 1.5,
            "border-color": "#0f172a",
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
            opacity: 0.8,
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
          selector: ".filtered-out",
          style: {
            display: "none",
          },
        },
      ],
      layout: {
        name: "cose",
        animate: false,
        randomize: false,
        idealEdgeLength: 95,
        nodeRepulsion: 5500,
        padding: 36,
      },
      wheelSensitivity: 0.25,
    });

    cy.on("tap", "node", (evt) => {
      const nodeData = evt.target.data();
      onSelectNode(nodeData);
    });

    cy.on("tap", "edge", (evt) => {
      const edgeData = evt.target.data();
      onSelectEdge(edgeData);
    });

    cyRef.current = cy;
    return () => {
      cy.destroy();
      cyRef.current = null;
    };
  }, [data, showSuppressed]);

  // Apply filters, search highlights, focus neighbourhood, and seed-to-node path highlight
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;

    cy.batch(() => {
      cy.elements().removeClass("filtered-out dimmed path-highlight search-match");

      // 1. Node type and confidence-band filters (never hide the seed node)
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

      // 2. Edge filters (weak edges toggle + hide edges attached to filtered-out nodes)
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

      // 3. Focus neighbourhood mode
      if (focusNodeId) {
        const targetNode = cy.getElementById(focusNodeId);
        if (targetNode && targetNode.length > 0) {
          const hood = targetNode.closedNeighborhood();
          cy.elements().not(hood).addClass("dimmed");
        }
      }

      // 4. Graph search highlight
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

      // 5. Seed-to-node path highlight when a node is selected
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
  }, [
    enabledTypes,
    bandFilter,
    hideWeakEdges,
    graphSearch,
    focusNodeId,
    selectedItem,
    indicatorPathMap,
    showSuppressed,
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

  const handleFit = () => {
    cyRef.current?.fit(undefined, 36);
  };

  const handleRelayout = () => {
    cyRef.current
      ?.layout({
        name: "cose",
        animate: false,
        randomize: true,
        idealEdgeLength: 95,
        nodeRepulsion: 5500,
        padding: 36,
      })
      .run();
  };

  const selectedNodeId = selectedItem?.kind === "node" ? selectedItem.data.id : null;
  const selectedPath = selectedNodeId ? indicatorPathMap.get(selectedNodeId) || [] : [];

  return (
    <div className="flex-1 flex flex-col min-w-0 bg-slate-950">
      {/* Toolbar & Filters */}
      <div className="border-b border-slate-800 bg-slate-900/50 px-4 py-2.5 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={handleFit}
              className="px-2.5 py-1.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200 cursor-pointer"
            >
              Fit to screen
            </button>
            <button
              type="button"
              onClick={handleRelayout}
              className="px-2.5 py-1.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200 cursor-pointer"
            >
              Re-run layout
            </button>
            <button
              type="button"
              disabled={!selectedNodeId}
              onClick={() => selectedNodeId && setFocusNodeId(selectedNodeId)}
              className="px-2.5 py-1.5 rounded bg-cyan-950 hover:bg-cyan-900 disabled:opacity-40 border border-cyan-700 text-xs font-medium text-cyan-200 cursor-pointer"
            >
              Focus neighbourhood
            </button>
            {focusNodeId && (
              <button
                type="button"
                onClick={() => setFocusNodeId(null)}
                className="px-2.5 py-1.5 rounded bg-amber-950 hover:bg-amber-900 border border-amber-600 text-xs font-medium text-amber-200 cursor-pointer"
              >
                Reset focus
              </button>
            )}
            <button
              type="button"
              onClick={() => setShowLegend((v) => !v)}
              className="px-2.5 py-1.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-300 cursor-pointer"
            >
              {showLegend ? "Hide legend" : "Show legend"}
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <input
              type="text"
              value={graphSearch}
              onChange={(e) => setGraphSearch(e.target.value)}
              placeholder="Highlight nodes..."
              className="w-44 rounded bg-slate-950 border border-slate-700 px-2.5 py-1 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-cyan-400"
            />
            <select
              aria-label="Filter by confidence band"
              value={bandFilter}
              onChange={(e) => setBandFilter(e.target.value)}
              className="rounded bg-slate-950 border border-slate-700 px-2.5 py-1 text-xs text-slate-200 focus:outline-none focus:border-cyan-400"
            >
              <option value="All">Confidence: All</option>
              <option value="High">High only</option>
              <option value="Medium">Medium only</option>
              <option value="Low">Low only</option>
            </select>
            <label className="inline-flex items-center gap-1.5 text-xs text-slate-300 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={hideWeakEdges}
                onChange={(e) => setHideWeakEdges(e.target.checked)}
                className="accent-cyan-400"
              />
              Hide weak relationships
            </label>
            <label className="inline-flex items-center gap-1.5 text-xs text-slate-300 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={showSuppressed}
                onChange={(e) => setShowSuppressed(e.target.checked)}
                className="accent-amber-400"
              />
              Show suppressed edges ({data?.graph?.suppressed_edges?.length || 0})
            </label>
          </div>
        </div>

        {/* Indicator type filter checkboxes */}
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="text-slate-400 font-medium">Types:</span>
          {INDICATOR_TYPES.map((t) => {
            const meta = TYPE_META[t];
            return (
              <label
                key={t}
                className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-200 cursor-pointer select-none"
              >
                <input
                  type="checkbox"
                  checked={enabledTypes.has(t)}
                  onChange={() => toggleType(t)}
                  className="accent-cyan-400"
                />
                <span
                  className="h-2.5 w-2.5 rounded-full inline-block"
                  style={{ backgroundColor: meta.color }}
                />
                <span>{meta.label}</span>
              </label>
            );
          })}
        </div>

        {selectedPath.length > 1 && (
          <div className="text-xs text-amber-200 bg-amber-950/40 border border-amber-700/50 rounded px-2.5 py-1 flex flex-wrap items-center gap-1.5">
            <span className="font-semibold">Seed-to-node path highlighted:</span>
            {selectedPath.map((pid, idx) => (
              <span key={`${pid}-${idx}`} className="font-mono">
                {indicatorLookup.get(pid)?.value || pid}
                {idx < selectedPath.length - 1 ? " -> " : ""}
              </span>
            ))}
          </div>
        )}
      </div>

      {/* Canvas & Legend overlay */}
      <div className="relative flex-1 min-h-[460px]">
        <div ref={containerRef} className="w-full h-full" />

        {showLegend && (
          <div className="absolute bottom-3 left-3 z-10 rounded-lg border border-slate-700 bg-slate-900/92 backdrop-blur px-3.5 py-2.5 text-xs space-y-2 max-w-md shadow-xl">
            <div className="font-semibold text-slate-200">Legend (Shape, Colour &amp; Line Style)</div>
            <div className="grid grid-cols-4 gap-x-3 gap-y-1 text-slate-300">
              {INDICATOR_TYPES.map((t) => {
                const m = TYPE_META[t];
                return (
                  <div key={t} className="flex items-center gap-1.5">
                    <span className="h-2.5 w-2.5 rounded-sm shrink-0" style={{ backgroundColor: m.color }} />
                    <span className="truncate" title={`${m.label} (${m.shape})`}>
                      {m.label}
                    </span>
                  </div>
                );
              })}
            </div>
            <div className="border-t border-slate-800 pt-1.5 flex flex-wrap items-center gap-3 text-slate-300">
              <span className="inline-flex items-center gap-1.5">
                <span className="w-6 border-t-[3.5px] border-emerald-400 inline-block" /> High (solid thick)
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="w-6 border-t-[1.8px] border-amber-400 inline-block" /> Medium (solid thin)
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="w-6 border-t-[2px] border-dotted border-slate-400 inline-block" /> Low (dotted)
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="w-6 border-t-[2px] border-dashed border-slate-500 inline-block" /> Suppressed (dashed)
              </span>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
