export default function Header({ stats }) {
  return (
    <header className="border-b border-slate-800 bg-slate-900/70 px-6 py-3.5 flex flex-wrap items-center justify-between gap-4">
      <div className="flex items-center gap-3">
        <h1 className="text-lg font-semibold text-slate-100">
          Graph Pivot Investigation
        </h1>
        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-amber-950/70 text-amber-200 border border-amber-600/60">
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
            <strong className="text-slate-100">{stats.total_evidence}</strong> evidence records
          </span>
        </div>
      )}
    </header>
  );
}
