import { useEffect, useRef, useState } from "react";
import { downloadCasefile, fetchReplay, fetchStats, fetchTakedownDrafts, investigateSeed } from "./api/client";
import GraphCanvas from "./components/GraphCanvas";
import Header from "./components/Header";
import InspectorPanel from "./components/InspectorPanel";
import SeedBar from "./components/SeedBar";
import Sidebar from "./components/Sidebar";
import CampaignsPage from "./components/CampaignsPage";
import TakedownModal from "./components/TakedownModal";

export default function App() {
  const [stats, setStats] = useState(null);
  const [seedInput, setSeedInput] = useState("trafficdues@examplebank");
  const [depth, setDepth] = useState(4);
  const [minConf, setMinConf] = useState(0.35);

  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [replayLoading, setReplayLoading] = useState(false);
  const [error, setError] = useState("");
  const [downloadingFormat, setDownloadingFormat] = useState(null);
  const [selectedItem, setSelectedItem] = useState(null);
  const [highlightCaseButtons, setHighlightCaseButtons] = useState(false);
  const [view, setView] = useState("graph");
  const [takedownOpen, setTakedownOpen] = useState(false);
  const [takedownLoading, setTakedownLoading] = useState(false);
  const [takedownDrafts, setTakedownDrafts] = useState([]);
  const [takedownError, setTakedownError] = useState("");

  const [replayState, setReplayState] = useState(null);
  const [reducedMotion, setReducedMotion] = useState(() =>
    typeof window !== "undefined" &&
    window.matchMedia &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );

  const caseButtonsRef = useRef(null);

  useEffect(() => {
    fetchStats()
      .then(setStats)
      .catch(() => {
        // Non-fatal; stats banner stays hidden if unavailable
      });
  }, []);

  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return undefined;
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const onChange = (e) => setReducedMotion(e.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  // Auto-advance timer during replay playback
  useEffect(() => {
    if (!replayState?.playing) return undefined;
    const lastIdx = replayState.steps.length - 1;
    if (replayState.stepIndex >= lastIdx) {
      setReplayState((prev) => (prev ? { ...prev, playing: false } : null));
      return undefined;
    }
    const timer = setTimeout(() => {
      setReplayState((prev) => {
        if (!prev || !prev.playing) return prev;
        const nextIdx = Math.min(prev.stepIndex + 1, prev.steps.length - 1);
        return {
          ...prev,
          stepIndex: nextIdx,
          playing: nextIdx < prev.steps.length - 1 ? prev.playing : false,
        };
      });
    }, replayState.speedMs);
    return () => clearTimeout(timer);
  }, [replayState]);

  const handleInvestigate = async (seedOverride) => {
    const targetSeed = (seedOverride ?? seedInput).trim();
    if (!targetSeed) return;
    setLoading(true);
    setError("");
    setSelectedItem(null);
    setReplayState(null);
    try {
      const data = await investigateSeed({
        seed: targetSeed,
        depth,
        min_conf: minConf,
      });
      setResult(data);
    } catch (err) {
      setError(err.message || "Investigation request failed.");
    } finally {
      setLoading(false);
    }
  };

  const handleStartReplay = async (seedOverride) => {
    const targetSeed = (seedOverride ?? seedInput).trim();
    if (!targetSeed) return;
    setReplayLoading(true);
    setError("");
    setSelectedItem(null);
    try {
      const needsInvestigate =
        !result ||
        (result.seed.value.toLowerCase() !== targetSeed.toLowerCase() &&
          result.seed.id.toLowerCase() !== targetSeed.toLowerCase()) ||
        result.params.depth !== depth ||
        result.params.min_conf !== minConf;

      const [invData, repData] = await Promise.all([
        needsInvestigate
          ? investigateSeed({ seed: targetSeed, depth, min_conf: minConf })
          : Promise.resolve(result),
        fetchReplay({ seed: targetSeed, depth, min_conf: minConf }),
      ]);
      setResult(invData);
      setReplayState({
        steps: repData.steps || [],
        stepIndex: 0,
        playing: false,
        speedMs: 1600,
      });
    } catch (err) {
      setError(err.message || "Failed to prepare investigation replay.");
    } finally {
      setReplayLoading(false);
    }
  };

  const handleDownloadCasefile = async (format) => {
    if (!result?.seed?.value) return;
    setDownloadingFormat(format);
    setError("");
    try {
      await downloadCasefile({
        seed: result.seed.value,
        depth: result.params.depth,
        min_conf: result.params.min_conf,
        format,
      });
    } catch (err) {
      setError(err.message || `Failed to export ${format.toUpperCase()} case file.`);
    } finally {
      setDownloadingFormat(null);
    }
  };

  const handleDraftTakedown = async () => {
    if (!result?.seed?.value) return;
    setTakedownOpen(true);
    setTakedownLoading(true);
    setTakedownError("");
    try {
      const data = await fetchTakedownDrafts({
        seed: result.seed.value,
        depth: result.params.depth,
        min_conf: result.params.min_conf,
      });
      setTakedownDrafts(data.drafts || []);
    } catch (err) {
      setTakedownError(err.message || "Unable to prepare takedown drafts.");
    } finally {
      setTakedownLoading(false);
    }
  };

  const handleCaseFilesSidebarClick = () => {
    caseButtonsRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    setHighlightCaseButtons(true);
    setTimeout(() => setHighlightCaseButtons(false), 1800);
    if (!result) {
      setError("Run an investigation first to export PDF or JSON case files.");
    }
  };

  const handleViewCampaignInGraph = (memberDomainId) => {
    setView("graph");
    setSeedInput(memberDomainId);
    handleInvestigate(memberDomainId);
  };

  const bandCounts = (result?.indicators || []).reduce(
    (acc, item) => {
      acc[item.confidence_band] = (acc[item.confidence_band] || 0) + 1;
      return acc;
    },
    { High: 0, Medium: 0, Low: 0 }
  );

  return (
    <div className="h-screen w-screen flex bg-slate-950 text-slate-100 overflow-hidden">
      <Sidebar
        onCaseFilesClick={handleCaseFilesSidebarClick}
        onInvestigateClick={() => setView("graph")}
        onCampaignsClick={() => setView("campaigns")}
        activeView={view}
        hasResult={Boolean(result)}
      />

      <div className="flex-1 flex flex-col min-w-0 min-h-0 overflow-hidden">
        <Header stats={stats} />

        <SeedBar
          seedInput={seedInput}
          onSeedInputChange={setSeedInput}
          depth={depth}
          onDepthChange={setDepth}
          minConf={minConf}
          onMinConfChange={setMinConf}
          onInvestigate={handleInvestigate}
          onReplay={handleStartReplay}
          onDownloadCasefile={handleDownloadCasefile}
          onDraftTakedown={handleDraftTakedown}
          loading={loading}
          replayLoading={replayLoading}
          downloadingFormat={downloadingFormat}
          draftLoading={takedownLoading}
          hasResult={Boolean(result)}
          highlightCaseButtons={highlightCaseButtons}
          caseButtonsRef={caseButtonsRef}
        />

        {error && (
          <div
            role="alert"
            className="shrink-0 mx-5 mt-2 rounded-lg border border-rose-700 bg-rose-950/70 px-3.5 py-1.5 text-xs text-rose-200 flex items-center justify-between"
          >
            <span>{error}</span>
            <button
              type="button"
              onClick={() => setError("")}
              className="underline text-rose-300 hover:text-white cursor-pointer"
            >
              Dismiss
            </button>
          </div>
        )}

        {result && (
          <div className="shrink-0 border-b border-slate-800 bg-slate-900/60 px-5 py-1.5 flex items-center justify-between gap-3 text-xs overflow-x-auto">
            <div className="flex items-center gap-4 whitespace-nowrap">
              <span>
                Seed: <strong className="font-mono text-cyan-300">{result.seed.value}</strong>
              </span>
              <span>
                Indicators: <strong className="text-slate-100">{result.indicators.length}</strong>
              </span>
              <span>
                Edges: <strong className="text-slate-100">{result.graph.edges.length}</strong>{" "}
                <span className="text-slate-400">({result.links.length} links)</span>
              </span>
              <span>
                Suppressed: <strong className="text-slate-100">{result.suppressed_links.length}</strong>
              </span>
              <span>
                Runtime: <strong className="text-emerald-300">{result.runtime_ms} ms</strong>
              </span>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              <span className="px-2 py-0.5 rounded bg-emerald-950 border border-emerald-600 text-emerald-200 font-semibold">
                High: {bandCounts.High}
              </span>
              <span className="px-2 py-0.5 rounded bg-amber-950 border border-amber-600 text-amber-200 font-semibold">
                Medium: {bandCounts.Medium}
              </span>
              <span className="px-2 py-0.5 rounded bg-slate-800 border border-slate-600 text-slate-200 font-semibold">
                Low: {bandCounts.Low}
              </span>
            </div>
          </div>
        )}

        <main className="flex-1 flex min-h-0 overflow-hidden">
          {view === "campaigns" ? (
            <CampaignsPage onViewInGraph={handleViewCampaignInGraph} />
          ) : (loading || replayLoading) && !result ? (
            <div className="flex-1 flex items-center justify-center text-slate-300 text-sm">
              Running graph pivot investigation...
            </div>
          ) : !result ? (
            <div className="flex-1 flex items-center justify-center p-6">
              <div className="max-w-lg text-center space-y-3 rounded-xl border border-slate-800 bg-slate-900/50 p-7">
                <h2 className="text-lg font-semibold text-slate-100">
                  Start an Infrastructure Investigation
                </h2>
                <p className="text-sm text-slate-400 leading-relaxed">
                  Enter a synthetic domain, UPI handle, phone number, certificate, kit ID, or tracking ID above—or click an example seed button—to explore suspected and likely related infrastructure.
                </p>
              </div>
            </div>
          ) : (
            <>
              <GraphCanvas
                data={result}
                selectedItem={selectedItem}
                onSelectNode={(nodeData) => setSelectedItem({ kind: "node", data: nodeData })}
                onSelectEdge={(edgeData) => setSelectedItem({ kind: "edge", data: edgeData })}
                replayState={replayState}
                reducedMotion={reducedMotion}
                onReplayPlayToggle={() =>
                  setReplayState((prev) =>
                    prev
                      ? {
                          ...prev,
                          stepIndex:
                            !prev.playing && prev.stepIndex >= prev.steps.length - 1
                              ? 0
                              : prev.stepIndex,
                          playing: !prev.playing,
                        }
                      : null
                  )
                }
                onReplayPrev={() =>
                  setReplayState((prev) =>
                    prev
                      ? { ...prev, playing: false, stepIndex: Math.max(0, prev.stepIndex - 1) }
                      : null
                  )
                }
                onReplayNext={() =>
                  setReplayState((prev) =>
                    prev
                      ? {
                          ...prev,
                          playing: false,
                          stepIndex: Math.min(prev.steps.length - 1, prev.stepIndex + 1),
                        }
                      : null
                  )
                }
                onReplaySpeedChange={(speedMs) =>
                  setReplayState((prev) => (prev ? { ...prev, speedMs } : null))
                }
                onExitReplay={() => setReplayState(null)}
              />
              <InspectorPanel selectedItem={selectedItem} investigationData={result} />
            </>
          )}
        </main>
      </div>
      {takedownOpen && (
        <TakedownModal
          drafts={takedownDrafts}
          loading={takedownLoading}
          error={takedownError}
          onClose={() => setTakedownOpen(false)}
        />
      )}
    </div>
  );
}
