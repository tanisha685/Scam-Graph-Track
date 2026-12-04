const NAV_ITEMS = [
  { id: "investigate", label: "Investigate", active: true },
  { id: "evidence", label: "Evidence", active: false },
  { id: "campaigns", label: "Campaigns", active: false },
  { id: "timeline", label: "Timeline", active: false },
  { id: "casefiles", label: "Case Files", active: false },
  { id: "assistant", label: "Assistant", active: false },
];

export default function Sidebar() {
  return (
    <aside className="w-60 shrink-0 border-r border-slate-800 bg-slate-900/90 flex flex-col">
      <div className="px-5 py-5 border-b border-slate-800">
        <div className="flex items-center gap-2.5">
          <div className="h-8 w-8 rounded-lg bg-cyan-500/20 border border-cyan-400/50 flex items-center justify-center text-cyan-300 font-bold text-base">
            S
          </div>
          <div>
            <div className="text-base font-bold tracking-tight text-slate-100">ScamScope</div>
            <div className="text-xs text-slate-400">Infrastructure Explorer</div>
          </div>
        </div>
      </div>

      <nav className="flex-1 px-3 py-4 space-y-1.5" aria-label="Primary Navigation">
        {NAV_ITEMS.map((item) =>
          item.active ? (
            <button
              key={item.id}
              type="button"
              className="w-full flex items-center justify-between px-3.5 py-2.5 rounded-lg bg-cyan-500/15 border border-cyan-500/40 text-cyan-200 font-semibold text-sm text-left"
            >
              <span>{item.label}</span>
              <span className="text-[11px] uppercase tracking-wider px-1.5 py-0.5 rounded bg-cyan-500/20 text-cyan-200">
                Active
              </span>
            </button>
          ) : (
            <button
              key={item.id}
              type="button"
              disabled
              aria-disabled="true"
              className="w-full flex items-center justify-between px-3.5 py-2.5 rounded-lg text-slate-500 bg-slate-900/40 border border-transparent text-sm text-left cursor-not-allowed"
            >
              <span>{item.label}</span>
              <span className="text-[11px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400 border border-slate-700">
                Coming soon
              </span>
            </button>
          )
        )}
      </nav>

      <div className="p-4 border-t border-slate-800 text-xs text-slate-400 space-y-1">
        <div className="font-semibold text-slate-300">Scope Notice</div>
        <p className="leading-relaxed">
          Infrastructure links only. Indicators reflect suspected or likely related clusters, never individuals.
        </p>
      </div>
    </aside>
  );
}
