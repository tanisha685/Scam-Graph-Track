import { useEffect, useState } from "react";
import { fetchEvidenceDetail, fetchIndicatorDetail } from "../api/client";
import { BAND_META, TYPE_META } from "../constants/graphMeta";

function BandBadge({ band, score }) {
  const meta = BAND_META[band] || BAND_META.Low;
  return (
    <span className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded border text-xs font-bold ${meta.badgeClass}`}>
      <span>{meta.label}</span>
      {score !== undefined && score !== null && (
        <span className="font-mono font-normal">({Number(score).toFixed(3)})</span>
      )}
    </span>
  );
}

export default function InspectorPanel({ selectedItem, investigationData }) {
  const [nodeDetail, setNodeDetail] = useState(null);
  const [nodeLoading, setNodeLoading] = useState(false);
  const [nodeError, setNodeError] = useState("");

  const [evidenceCache, setEvidenceCache] = useState({});
  const [expandedEvidenceIds, setExpandedEvidenceIds] = useState(() => new Set());
  const [evidenceLoadingId, setEvidenceLoadingId] = useState(null);

  useEffect(() => {
    setNodeError("");
    setNodeDetail(null);
    setExpandedEvidenceIds(new Set());

    if (selectedItem?.kind === "node") {
      const id = selectedItem.data.id;
      let cancelled = false;
      setNodeLoading(true);
      fetchIndicatorDetail(id)
        .then((res) => {
          if (!cancelled) setNodeDetail(res);
        })
        .catch((err) => {
          if (!cancelled) setNodeError(err.message);
        })
        .finally(() => {
          if (!cancelled) setNodeLoading(false);
        });
      return () => {
        cancelled = true;
      };
    }
    return undefined;
  }, [selectedItem]);

  const handleToggleEvidence = async (evId) => {
    setExpandedEvidenceIds((prev) => {
      const next = new Set(prev);
      if (next.has(evId)) next.delete(evId);
      else next.add(evId);
      return next;
    });

    if (!evidenceCache[evId]) {
      setEvidenceLoadingId(evId);
      try {
        const res = await fetchEvidenceDetail(evId);
        setEvidenceCache((prev) => ({ ...prev, [evId]: res.evidence }));
      } catch (err) {
        setEvidenceCache((prev) => ({
          ...prev,
          [evId]: { id: evId, description: `Could not load evidence: ${err.message}`, source: "error", observed_at: "-" },
        }));
      } finally {
        setEvidenceLoadingId(null);
      }
    }
  };

  const indLookup = new Map();
  if (investigationData) {
    indLookup.set(investigationData.seed.id, investigationData.seed);
    for (const ind of investigationData.indicators || []) {
      indLookup.set(ind.id, ind);
    }
  }

  return (
    <aside className="w-88 xl:w-96 shrink-0 border-l border-slate-800 bg-slate-900/80 flex flex-col min-h-0 overflow-hidden">
      <div className="shrink-0 px-4 py-2.5 border-b border-slate-800 flex items-center justify-between">
        <h2 className="text-sm font-semibold text-slate-100">Inspector</h2>
        {selectedItem && (
          <span className="text-xs text-slate-400 uppercase tracking-wider">
            {selectedItem.kind}
          </span>
        )}
      </div>

      <div className="flex-1 min-h-0 overflow-y-auto p-4 space-y-4 text-sm">
        {!selectedItem && (
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4 text-slate-400 text-xs leading-relaxed">
            Click any node or edge in the graph to inspect confidence bands, synthetic observation timestamps, relationships, and clickable evidence records.
          </div>
        )}

        {selectedItem?.kind === "node" && (() => {
          const d = selectedItem.data;
          const tMeta = TYPE_META[d.type] || { label: d.type, badgeClass: "bg-slate-800 text-slate-200 border-slate-600" };
          const path = indLookup.get(d.id)?.path || [];
          return (
            <div className="space-y-4">
              <div className="space-y-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className={`text-xs px-2 py-0.5 rounded border font-semibold ${tMeta.badgeClass}`}>
                    {tMeta.label}
                  </span>
                  <BandBadge band={d.confidence_band} score={d.display_confidence} />
                  {d.is_seed && (
                    <span className="text-xs px-2 py-0.5 rounded bg-cyan-950 text-cyan-200 border border-cyan-600 font-bold">
                      SEED
                    </span>
                  )}
                </div>
                <div className="font-mono text-sm text-slate-100 break-all bg-slate-950 border border-slate-800 rounded p-2.5">
                  {d.value}
                </div>
                <div className="grid grid-cols-2 gap-2 text-xs text-slate-300">
                  <div className="bg-slate-950/70 border border-slate-800 rounded p-2">
                    <div className="text-slate-400">Indicator ID</div>
                    <div className="font-mono text-slate-100">{d.id}</div>
                  </div>
                  <div className="bg-slate-950/70 border border-slate-800 rounded p-2">
                    <div className="text-slate-400">Hop Distance</div>
                    <div className="font-semibold text-slate-100">
                      {d.hop >= 0 ? `${d.hop} hop(s)` : "Ignored hub"}
                    </div>
                  </div>
                </div>
              </div>

              {path.length > 0 && (
                <div className="space-y-1">
                  <div className="text-xs font-semibold text-slate-300">Seed-to-Node Path</div>
                  <div className="text-xs font-mono text-amber-200 bg-slate-950 border border-slate-800 rounded p-2 break-all">
                    {path.map((pid) => indLookup.get(pid)?.value || pid).join(" -> ")}
                  </div>
                </div>
              )}

              {nodeLoading && (
                <div className="text-xs text-cyan-300">Loading indicator metadata...</div>
              )}
              {nodeError && (
                <div className="text-xs text-rose-300 bg-rose-950/50 border border-rose-700 rounded p-2">
                  {nodeError}
                </div>
              )}

              {nodeDetail && (
                <div className="space-y-4">
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <div className="bg-slate-950/70 border border-slate-800 rounded p-2">
                      <div className="text-slate-400">First Seen (Synthetic)</div>
                      <div className="font-mono text-slate-200 mt-0.5">{nodeDetail.indicator.first_seen}</div>
                    </div>
                    <div className="bg-slate-950/70 border border-slate-800 rounded p-2">
                      <div className="text-slate-400">Last Seen (Synthetic)</div>
                      <div className="font-mono text-slate-200 mt-0.5">{nodeDetail.indicator.last_seen}</div>
                    </div>
                  </div>

                  <div className="space-y-2">
                    <div className="text-xs font-semibold text-slate-200">
                      Direct Relationships ({nodeDetail.relationships.length})
                    </div>
                    <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
                      {nodeDetail.relationships.map((rel) => (
                        <div
                          key={rel.id}
                          className="rounded border border-slate-800 bg-slate-950/80 p-2.5 text-xs space-y-1.5"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono text-cyan-300">{rel.relationship}</span>
                            {rel.suppressed ? (
                              <span className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-600 text-[11px]">
                                Ignored as weak evidence
                              </span>
                            ) : (
                              <BandBadge band={rel.confidence_band} score={rel.strength} />
                            )}
                          </div>
                          <div className="font-mono text-slate-200 break-all">
                            {rel.peer.value} <span className="text-slate-500">({rel.peer.type})</span>
                          </div>
                          <div className="text-slate-400 leading-relaxed">{rel.reason}</div>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              )}
            </div>
          );
        })()}

        {selectedItem?.kind === "edge" && (() => {
          const e = selectedItem.data;
          const srcLabel = indLookup.get(e.source)?.value || e.source;
          const tgtLabel = indLookup.get(e.target)?.value || e.target;
          const evIds = e.evidence_ids || [];

          return (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-xs px-2 py-0.5 rounded bg-slate-800 text-cyan-300 border border-slate-700">
                  {e.relationship}
                </span>
                {e.isSuppressed ? (
                  <span className="text-xs px-2 py-0.5 rounded bg-slate-800 text-slate-200 border border-slate-500 font-semibold">
                    IGNORED AS WEAK EVIDENCE
                  </span>
                ) : (
                  <BandBadge band={e.confidence_band} score={e.strength} />
                )}
              </div>

              <div className="space-y-2 text-xs bg-slate-950 border border-slate-800 rounded p-3">
                <div>
                  <span className="text-slate-400">Source:</span>{" "}
                  <span className="font-mono text-slate-100 break-all">{srcLabel}</span>{" "}
                  <span className="text-slate-500">({e.source})</span>
                </div>
                <div>
                  <span className="text-slate-400">Target:</span>{" "}
                  <span className="font-mono text-slate-100 break-all">{tgtLabel}</span>{" "}
                  <span className="text-slate-500">({e.target})</span>
                </div>
              </div>

              <div className="space-y-1">
                <div className="text-xs font-semibold text-slate-300">
                  {e.isSuppressed ? "Why This Edge Was Ignored" : "Plain-Language Reason"}
                </div>
                <p className="text-xs text-slate-200 leading-relaxed bg-slate-950/70 border border-slate-800 rounded p-3">
                  {e.reason}
                </p>
              </div>

              <div className="space-y-2">
                <div className="text-xs font-semibold text-slate-300">
                  Evidence Records ({evIds.length}) — click ID to expand
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {evIds.map((eid) => {
                    const active = expandedEvidenceIds.has(eid);
                    return (
                      <button
                        key={eid}
                        type="button"
                        onClick={() => handleToggleEvidence(eid)}
                        className={`px-2 py-1 rounded text-xs font-mono border cursor-pointer ${
                          active
                            ? "bg-cyan-950 text-cyan-200 border-cyan-500"
                            : "bg-slate-800 hover:bg-slate-700 text-slate-200 border-slate-700"
                        }`}
                      >
                        {eid}
                      </button>
                    );
                  })}
                </div>

                <div className="space-y-2">
                  {Array.from(expandedEvidenceIds).map((eid) => {
                    const ev = evidenceCache[eid];
                    if (evidenceLoadingId === eid && !ev) {
                      return (
                        <div key={eid} className="text-xs text-cyan-300 p-2">
                          Loading {eid}...
                        </div>
                      );
                    }
                    if (!ev) return null;
                    return (
                      <div
                        key={eid}
                        className="rounded border border-cyan-800/70 bg-slate-950 p-3 text-xs space-y-1.5"
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-mono font-bold text-cyan-300">{ev.id}</span>
                          <span className="text-slate-400">{ev.kind}</span>
                        </div>
                        <p className="text-slate-200 leading-relaxed">{ev.description}</p>
                        <div className="text-slate-400 flex flex-wrap justify-between gap-2 pt-1 border-t border-slate-800">
                          <span>Source: {ev.source}</span>
                          <span className="font-mono">{ev.observed_at}</span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          );
        })()}
      </div>
    </aside>
  );
}
