async function parseError(res) {
  try {
    const body = await res.json();
    if (body && typeof body.detail === "string") {
      return body.detail;
    }
  } catch {
    // ignore parse failure
  }
  return `Request failed with HTTP ${res.status}`;
}

export async function fetchStats() {
  const res = await fetch("/api/stats");
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function fetchCampaigns() {
  const res = await fetch("/api/campaigns");
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function searchIndicators(query, limit = 8) {
  const params = new URLSearchParams({ q: query, limit: String(limit) });
  const res = await fetch(`/api/search?${params.toString()}`);
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function investigateSeed({ seed, depth = 4, min_conf = 0.35 }) {
  const res = await fetch("/api/investigate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ seed, depth, min_conf }),
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function fetchReplay({ seed, depth = 4, min_conf = 0.35 }) {
  const res = await fetch("/api/replay", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ seed, depth, min_conf }),
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function fetchTakedownDrafts({ seed, depth = 4, min_conf = 0.35 }) {
  const res = await fetch("/api/takedown-drafts", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ seed, depth, min_conf }),
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function fetchIndicatorDetail(indicatorId) {
  const res = await fetch(`/api/indicator/${encodeURIComponent(indicatorId)}`);
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function fetchEvidenceDetail(evidenceId) {
  const res = await fetch(`/api/evidence/${encodeURIComponent(evidenceId)}`);
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function downloadCasefile({ seed, depth = 4, min_conf = 0.35, format = "pdf" }) {
  const res = await fetch(`/api/casefile?format=${encodeURIComponent(format)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ seed, depth, min_conf }),
  });
  if (!res.ok) throw new Error(await parseError(res));

  const disposition = res.headers.get("Content-Disposition") || "";
  const match = disposition.match(/filename="([^"]+)"/i);
  const filename = match ? match[1] : `scamscope-case.${format}`;
  const blob = await res.blob();

  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
