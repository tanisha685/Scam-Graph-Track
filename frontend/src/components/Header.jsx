export default function Header({ stats }) {
  return (
    <header className="shrink-0 border-b border-slate-800 bg-slate-900/70 px-5 py-2 flex flex-wrap items-center justify-between gap-3">
      <div className="flex items-center gap-3">
        <h1 className="text-base font-semibold text-slate-100">
          Graph Pivot Investigation
        </h1>
        <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-950/70 text-amber-200 border border-amber-600/60">
          <span className="h-2 w-2 rounded-full bg-amber-400" aria-hidden="true" />
          Synthetic data
        </span>
      </div>

      {stats && (
        <div className="flex items-center gap-4 text-xs text-slate-300">
          <span>
            <strong className="text-slate-100">{stats.total_indicators}</strong> indicators
          </span>
          <span>
            <strong className="text-slate-100">{stats.total_relationships}</strong> relationships
          </span>
          <span>
            <strong className="text-slate-100">{stats.total_evidence}</strong> evidence
          </span>
        </div>
      )}
    </header>
  );
}
