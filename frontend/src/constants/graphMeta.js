export const INDICATOR_TYPES = [
  "domain",
  "ip",
  "upi",
  "phone",
  "cert_fingerprint",
  "kit_id",
  "tracking_id",
  "email",
];

export const TYPE_META = {
  domain: {
    label: "Domain",
    shape: "ellipse",
    color: "#38bdf8",
    badgeClass: "bg-sky-950 text-sky-300 border-sky-700",
  },
  ip: {
    label: "IP Address",
    shape: "rectangle",
    color: "#fb923c",
    badgeClass: "bg-orange-950 text-orange-300 border-orange-700",
  },
  upi: {
    label: "UPI Handle",
    shape: "diamond",
    color: "#34d399",
    badgeClass: "bg-emerald-950 text-emerald-300 border-emerald-700",
  },
  phone: {
    label: "Phone",
    shape: "triangle",
    color: "#a78bfa",
    badgeClass: "bg-violet-950 text-violet-300 border-violet-700",
  },
  cert_fingerprint: {
    label: "TLS Cert",
    shape: "hexagon",
    color: "#f472b6",
    badgeClass: "bg-pink-950 text-pink-300 border-pink-700",
  },
  kit_id: {
    label: "Kit ID",
    shape: "star",
    color: "#facc15",
    badgeClass: "bg-yellow-950 text-yellow-300 border-yellow-700",
  },
  tracking_id: {
    label: "Tracking ID",
    shape: "pentagon",
    color: "#2dd4bf",
    badgeClass: "bg-teal-950 text-teal-300 border-teal-700",
  },
  email: {
    label: "Email",
    shape: "round-rectangle",
    color: "#60a5fa",
    badgeClass: "bg-blue-950 text-blue-300 border-blue-700",
  },
};

export const BAND_META = {
  High: {
    label: "HIGH",
    text: "High",
    badgeClass: "bg-emerald-950 text-emerald-200 border-emerald-500",
    edgeColor: "#34d399",
    lineStyle: "solid",
    width: 3.5,
  },
  Medium: {
    label: "MEDIUM",
    text: "Medium",
    badgeClass: "bg-amber-950 text-amber-200 border-amber-500",
    edgeColor: "#fbbf24",
    lineStyle: "solid",
    width: 1.8,
  },
  Low: {
    label: "LOW",
    text: "Low",
    badgeClass: "bg-slate-800 text-slate-200 border-slate-500",
    edgeColor: "#94a3b8",
    lineStyle: "dotted",
    width: 1.5,
  },
};

export const EXAMPLE_SEEDS = [
  {
    label: "Domain seed",
    seed: "traffic-check-01.example",
    hint: "Domain",
  },
  {
    label: "UPI seed",
    seed: "trafficdues@examplebank",
    hint: "UPI",
  },
  {
    label: "Phone seed",
    seed: "+91-00000-41571",
    hint: "Phone",
  },
  {
    label: "Wildcard-cert domain",
    seed: "highway-toll-19.example",
    hint: "Cert Decoy",
  },
];
