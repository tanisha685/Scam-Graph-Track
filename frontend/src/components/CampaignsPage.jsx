import { useEffect, useState } from "react";
import { fetchCampaigns } from "../api/client";

function formatTimestamp(value) {
  if (!value) return "Unknown";
  return value.replace("T", " ").replace("Z", " UTC");
}

export default function CampaignsPage({ onViewInGraph }) {
  const [campaigns, setCampaigns] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    fetchCampaigns()
      .then((data) => {
        if (!active) return;
        setCampaigns(data.campaigns || []);
      })
      .catch((err) => {
        if (!active) return;
        setError(err.message || "Unable to load campaigns.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  if (loading) {
    return (
      <div className="flex-1 flex items-center justify-center text-sm text-slate-300">
        Loading campaigns...
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex-1 flex items-center justify-center p-6">
        <div role="alert" className="max-w-lg rounded-xl border border-rose-700 bg-rose-950/70 px-5 py-4 text-sm text-rose-200">
          <strong className="block mb-1">Campaign data could not be loaded</strong>
          {error}
        </div>
      </div>
    );
  }

  return (
    <div className="flex-1 overflow-y-auto p-5">
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">Likely Campaigns</h2>
          <p className="mt-1 text-xs text-slate-400">
            Infrastructure clusters detected from shared synthetic attribution fingerprints.
          </p>
        </div>
        <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-950/70 text-amber-200 border border-amber-600/60">
          Synthetic data
        </span>
      </div>

      {campaigns.length === 0 ? (
        <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-7 text-sm text-slate-400">
          No campaign clusters were detected.
        </div>
      ) : (
        <div className="grid gap-4 xl:grid-cols-2">
          {campaigns.map((campaign) => {
            const memberDomain = (campaign.indicator_ids || []).find((indicatorId) =>
              indicatorId.startsWith("dom_")
            );
            return (
              <article
                key={campaign.campaign_id}
                className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 shadow-lg shadow-slate-950/20"
              >
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h3 className="text-base font-semibold text-cyan-200">
                      {campaign.campaign_id}
                    </h3>
                    <p className="mt-1 text-xs text-slate-400">
                      {campaign.size} indicators
                    </p>
                  </div>
                  <button
                    type="button"
                    disabled={!memberDomain}
                    onClick={() => memberDomain && onViewInGraph(memberDomain)}
                    className="shrink-0 rounded-lg border border-cyan-500/50 bg-cyan-500/10 px-3 py-1.5 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/20 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    View in graph
                  </button>
                </div>

                <div className="mt-3 flex flex-wrap gap-2 text-xs">
                  <span className="rounded border border-slate-700 bg-slate-950/60 px-2 py-1 text-slate-300">
                    First seen: {formatTimestamp(campaign.first_seen)}
                  </span>
                  <span className="rounded border border-slate-700 bg-slate-950/60 px-2 py-1 text-slate-300">
                    Last seen: {formatTimestamp(campaign.last_seen)}
                  </span>
                </div>

                <p className="mt-3 text-sm leading-relaxed text-slate-300">
                  {campaign.profile}
                </p>

                <div className="mt-4">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Top shared fingerprints
                  </h4>
                  <div className="mt-2 space-y-1.5">
                    {(campaign.top_shared_fingerprints || []).length ? (
                      campaign.top_shared_fingerprints.map((fingerprint) => (
                        <div
                          key={fingerprint.id}
                          className="flex items-center justify-between gap-3 rounded-lg border border-slate-800 bg-slate-950/50 px-3 py-2 text-xs"
                        >
                          <span className="truncate font-mono text-slate-200" title={fingerprint.value}>
                            {fingerprint.value}
                          </span>
                          <span className="shrink-0 rounded bg-slate-800 px-2 py-0.5 text-slate-300">
                            Fanout: {fingerprint.fanout}
                          </span>
                        </div>
                      ))
                    ) : (
                      <div className="text-xs text-slate-500">No shared fingerprints listed.</div>
                    )}
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
