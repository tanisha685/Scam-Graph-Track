const COMING_SOON_ITEMS = [
  { id: "evidence", label: "Evidence" },
  { id: "timeline", label: "Timeline" },
  { id: "assistant", label: "Assistant" },
];

export default function Sidebar({
  onCaseFilesClick,
  onInvestigateClick,
  onCampaignsClick,
  activeView,
  hasResult,
}) {
  return (
    <aside className="w-56 shrink-0 border-r border-slate-800 bg-slate-900/90 flex flex-col">
      <div className="px-4 py-3.5 border-b border-slate-800">
        <div className="flex items-center gap-2.5">
          <div className="h-7 w-7 rounded-lg bg-cyan-500/20 border border-cyan-400/50 flex items-center justify-center text-cyan-300 font-bold text-sm">
            S
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight text-slate-100">ScamScope</div>
            <div className="text-[11px] text-slate-400">Infrastructure Explorer</div>
          </div>
        </div>
      </div>

      <nav className="flex-1 px-2.5 py-3 space-y-1" aria-label="Primary Navigation">
        <button
          type="button"
          onClick={onInvestigateClick}
          className={`w-full flex items-center justify-between px-3 py-2 rounded-lg border text-sm text-left ${
            activeView === "graph"
              ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-200 font-semibold"
              : "text-slate-300 border-slate-800 hover:bg-slate-800/80"
          }`}
        >
          <span>Investigate</span>
        </button>

        <button
          type="button"
          onClick={onCampaignsClick}
          className={`w-full flex items-center justify-between px-3 py-2 rounded-lg border text-sm text-left ${
            activeView === "campaigns"
              ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-200 font-semibold"
              : "text-slate-300 border-slate-800 hover:bg-slate-800/80"
          }`}
        >
          <span>Campaigns</span>
        </button>

        <button
          type="button"
          onClick={onCaseFilesClick}
          title={
            hasResult
              ? "Highlight PDF and JSON case file export buttons"
              : "Run an investigation first to export PDF or JSON case files"
          }
          className="w-full flex items-center justify-between px-3 py-2 rounded-lg text-slate-200 hover:bg-slate-800/80 border border-slate-800 hover:border-cyan-500/50 text-sm text-left transition-colors cursor-pointer"
        >
          <span>Case Files</span>
          <span className="text-[10px] uppercase tracking-wider px-1.5 py-0.5 rounded bg-emerald-950 text-emerald-300 border border-emerald-700">
            PDF / JSON
          </span>
        </button>

        {COMING_SOON_ITEMS.map((item) => (
          <button
            key={item.id}
            type="button"
            disabled
            aria-disabled="true"
            className="w-full flex items-center justify-between px-3 py-2 rounded-lg text-slate-500 bg-slate-900/40 border border-transparent text-sm text-left cursor-not-allowed"
          >
            <span>{item.label}</span>
            <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400 border border-slate-700">
              Coming soon
            </span>
          </button>
        ))}
      </nav>

      <div className="p-3.5 border-t border-slate-800 text-xs text-slate-400 space-y-1">
        <div className="font-semibold text-slate-300">Scope Notice</div>
        <p className="leading-snug text-[11px]">
          Infrastructure links only. Indicators reflect suspected or likely related clusters, never individuals.
        </p>
      </div>
    </aside>
  );
}
