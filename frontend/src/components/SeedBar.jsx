import { useEffect, useRef, useState } from "react";
import { searchIndicators } from "../api/client";
import { EXAMPLE_SEEDS, TYPE_META } from "../constants/graphMeta";

export default function SeedBar({
  seedInput,
  onSeedInputChange,
  depth,
  onDepthChange,
  minConf,
  onMinConfChange,
  onInvestigate,
  onReplay,
  onDownloadCasefile,
  onDraftTakedown,
  loading,
  replayLoading,
  downloadingFormat,
  draftLoading,
  hasResult,
  highlightCaseButtons,
  caseButtonsRef,
}) {
  const [suggestions, setSuggestions] = useState([]);
  const [open, setOpen] = useState(false);
  const containerRef = useRef(null);

  useEffect(() => {
    const handleOutside = (e) => {
      if (containerRef.current && !containerRef.current.contains(e.target)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, []);

  useEffect(() => {
    const q = seedInput.trim();
    if (q.length < 2) {
      setSuggestions([]);
      return;
    }
    let cancelled = false;
    const timer = setTimeout(async () => {
      try {
        const data = await searchIndicators(q, 8);
        if (!cancelled) {
          setSuggestions(data.results || []);
        }
      } catch {
        if (!cancelled) setSuggestions([]);
      }
    }, 140);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [seedInput]);

  const handleSubmit = (e) => {
    e.preventDefault();
    setOpen(false);
    if (seedInput.trim()) {
      onInvestigate(seedInput.trim());
    }
  };

  return (
    <section className="shrink-0 border-b border-slate-800 bg-slate-900/40 px-5 py-2.5 space-y-2">
      <form onSubmit={handleSubmit} className="flex flex-wrap items-center gap-2.5">
        <div className="relative flex-1 min-w-[240px]" ref={containerRef}>
          <input
            id="seed-input"
            aria-label="Seed Indicator"
            type="text"
            value={seedInput}
            onFocus={() => setOpen(true)}
            onChange={(e) => {
              onSeedInputChange(e.target.value);
              setOpen(true);
            }}
            placeholder="Enter domain, UPI, phone, cert, kit, tracking ID, or email..."
            className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-1.5 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-cyan-400"
          />

          {open && suggestions.length > 0 && (
            <ul
              role="listbox"
              className="absolute z-40 mt-1 w-full rounded-lg border border-slate-700 bg-slate-900 shadow-2xl max-h-60 overflow-y-auto divide-y divide-slate-800"
            >
              {suggestions.map((item) => {
                const meta = TYPE_META[item.type] || {
                  label: item.type,
                  badgeClass: "bg-slate-800 text-slate-200 border-slate-600",
                };
                return (
                  <li key={item.id}>
                    <button
                      type="button"
                      onClick={() => {
                        onSeedInputChange(item.value);
                        setOpen(false);
                        onInvestigate(item.value);
                      }}
                      className="w-full px-3 py-1.5 text-left hover:bg-slate-800 flex items-center justify-between gap-2 text-xs"
                    >
                      <span className="truncate font-mono text-slate-100">{item.value}</span>
                      <span className={`shrink-0 px-1.5 py-0.5 rounded border ${meta.badgeClass}`}>
                        {meta.label} · {item.id}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        <label className="flex items-center gap-1.5 text-xs text-slate-300">
          <span>Depth</span>
          <input
            id="depth-input"
            type="number"
            min={1}
            max={8}
            value={depth}
            onChange={(e) => onDepthChange(Number(e.target.value) || 4)}
            className="w-14 rounded-lg bg-slate-950 border border-slate-700 px-2 py-1.5 text-xs text-slate-100 focus:outline-none focus:border-cyan-400"
          />
        </label>

        <label className="flex items-center gap-1.5 text-xs text-slate-300">
          <span>Min</span>
          <input
            id="conf-input"
            type="number"
            min={0.05}
            max={0.95}
            step={0.05}
            value={minConf}
            onChange={(e) => onMinConfChange(Number(e.target.value))}
            className="w-16 rounded-lg bg-slate-950 border border-slate-700 px-2 py-1.5 text-xs text-slate-100 focus:outline-none focus:border-cyan-400"
          />
        </label>

        <button
          type="submit"
          disabled={loading || replayLoading || !seedInput.trim()}
          className="px-4 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 disabled:bg-slate-700 disabled:text-slate-400 text-slate-950 font-semibold text-sm transition-colors cursor-pointer"
        >
          {loading ? "Investigating..." : "Investigate"}
        </button>

        <button
          type="button"
          disabled={loading || replayLoading || !seedInput.trim()}
          onClick={() => onReplay(seedInput.trim())}
          className="px-3.5 py-1.5 rounded-lg border border-cyan-500/60 bg-cyan-950/70 hover:bg-cyan-900/80 disabled:opacity-40 text-cyan-200 font-semibold text-xs transition-colors cursor-pointer"
        >
          {replayLoading ? "Preparing replay..." : "Replay investigation"}
        </button>

        <div
          ref={caseButtonsRef}
          className={`flex items-center gap-1.5 rounded-lg transition-all ${
            highlightCaseButtons
              ? "ring-2 ring-cyan-400 ring-offset-2 ring-offset-slate-900"
              : ""
          }`}
        >
          <button
            type="button"
            disabled={!hasResult || Boolean(downloadingFormat)}
            onClick={() => onDownloadCasefile("pdf")}
            className="px-3 py-1.5 rounded-lg border border-slate-600 bg-slate-800 hover:bg-slate-700 disabled:opacity-40 text-slate-100 text-xs font-medium cursor-pointer"
          >
            {downloadingFormat === "pdf" ? "Exporting..." : "Download case file (PDF)"}
          </button>
          <button
            type="button"
            disabled={!hasResult || Boolean(downloadingFormat)}
            onClick={() => onDownloadCasefile("json")}
            className="px-2.5 py-1.5 rounded-lg border border-slate-600 bg-slate-800 hover:bg-slate-700 disabled:opacity-40 text-slate-100 text-xs font-medium cursor-pointer"
          >
            {downloadingFormat === "json" ? "..." : "(JSON)"}
          </button>
          <button
            type="button"
            disabled={!hasResult || draftLoading}
            onClick={onDraftTakedown}
            className="px-2.5 py-1.5 rounded-lg border border-amber-600/60 bg-amber-950/60 hover:bg-amber-900/70 disabled:opacity-40 text-amber-100 text-xs font-medium cursor-pointer"
          >
            {draftLoading ? "Preparing..." : "Draft takedown emails"}
          </button>
        </div>
      </form>

      <div className="flex flex-wrap items-center gap-1.5 text-xs">
        <span className="text-slate-400 font-medium mr-1">Examples:</span>
        {EXAMPLE_SEEDS.map((ex) => (
          <button
            key={ex.seed}
            type="button"
            onClick={() => {
              onSeedInputChange(ex.seed);
              setOpen(false);
              onInvestigate(ex.seed);
            }}
            className="px-2 py-0.5 rounded bg-slate-800/90 hover:bg-slate-700 border border-slate-700 text-slate-200 transition-colors cursor-pointer"
          >
            <span className="text-cyan-300 font-semibold">{ex.hint}:</span>{" "}
            <span className="font-mono">{ex.seed}</span>
          </button>
        ))}
      </div>
    </section>
  );
}
