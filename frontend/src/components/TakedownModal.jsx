export default function TakedownModal({ drafts, onClose, loading, error }) {
  const copyDraft = async (draft) => {
    await navigator.clipboard.writeText(
      `To: ${draft.address}\nSubject: ${draft.subject}\n\n${draft.body}`
    );
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Draft takedown emails"
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-5"
    >
      <div className="flex max-h-[85vh] w-full max-w-4xl flex-col rounded-xl border border-slate-700 bg-slate-900 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-800 px-5 py-3">
          <h2 className="text-base font-semibold text-slate-100">Draft takedown emails</h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-700 px-2.5 py-1 text-xs text-slate-300 hover:bg-slate-800"
          >
            Close
          </button>
        </div>

        <div className="overflow-y-auto p-5 space-y-4">
          {loading ? (
            <div className="text-sm text-slate-300">Preparing review-only drafts...</div>
          ) : error ? (
            <div role="alert" className="rounded-lg border border-rose-700 bg-rose-950/70 px-4 py-3 text-sm text-rose-200">
              {error}
            </div>
          ) : (
            drafts.map((draft) => (
              <article
                key={draft.recipient_type}
                className="rounded-xl border border-slate-700 bg-slate-950/60 overflow-hidden"
              >
                <div className="border-b border-amber-700/70 bg-amber-950/70 px-4 py-2 text-xs font-bold uppercase tracking-wider text-amber-200">
                  DRAFT
                </div>
                <div className="p-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0 text-xs text-slate-300">
                      <div><span className="text-slate-500">To:</span> {draft.address}</div>
                      <div className="mt-1"><span className="text-slate-500">Subject:</span> {draft.subject}</div>
                    </div>
                    <button
                      type="button"
                      onClick={() => copyDraft(draft)}
                      className="shrink-0 rounded-lg border border-cyan-500/50 bg-cyan-500/10 px-3 py-1.5 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/20"
                    >
                      Copy
                    </button>
                  </div>
                  <pre className="mt-4 whitespace-pre-wrap break-words rounded-lg border border-slate-800 bg-slate-900 p-3 text-xs leading-relaxed text-slate-200">
                    {draft.body}
                  </pre>
                </div>
              </article>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
