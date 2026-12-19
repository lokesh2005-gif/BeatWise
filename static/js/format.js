/** Pure formatting, badge derivation, and SVG sparkline helpers. */

export function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export function formatInrFull(val) {
  if (val == null || Number.isNaN(Number(val))) return "Rs 0";
  return "Rs " + Math.round(Number(val)).toLocaleString("en-IN");
}

export function formatInrShort(val) {
  if (val == null || Number.isNaN(Number(val))) return "Rs 0";
  const n = Number(val);
  const abs = Math.abs(n);
  const sign = n < 0 ? "-" : "";
  if (abs >= 1e7) return `${sign}Rs ${(abs / 1e7).toFixed(2).replace(/\.?0+$/, "")} Cr`;
  if (abs >= 1e5) return `${sign}Rs ${(abs / 1e5).toFixed(1).replace(/\.0$/, "")} L`;
  if (abs >= 1e3) return `${sign}Rs ${Math.round(abs / 1e3)} K`;
  return `${sign}Rs ${Math.round(abs)}`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function formatMonthShort(ym) {
  if (!ym || !ym.includes("-")) return String(ym || "");
  const m = parseInt(ym.split("-")[1], 10);
  return MONTHS[m - 1] || ym;
}

export function formatDayShort(isoDate) {
  if (!isoDate) return "";
  const parts = isoDate.slice(0, 10).split("-");
  if (parts.length !== 3) return isoDate;
  const d = parseInt(parts[2], 10);
  const m = MONTHS[parseInt(parts[1], 10) - 1] || parts[1];
  return `${d} ${m}`;
}

export function formatDurationMin(seconds) {
  if (seconds == null) return "—";
  const mins = Math.max(1, Math.round(Number(seconds) / 60));
  return `${mins} min`;
}

export function describeMomChange(lastVal, prevVal, momPct) {
  const last = Number(lastVal || 0);
  const prev = Number(prevVal || 0);
  if (prev === 0 && last === 0) return { word: "Flat", arrow: "→", tone: "neutral", text: "Flat (0%)" };
  if (prev === 0 && last > 0) return { word: "New", arrow: "↑", tone: "ok", text: "New ↑" };
  if (prev > 0 && last === 0) return { word: "Stopped", arrow: "↓", tone: "danger", text: "Stopped ↓ (-100%)" };
  const pct = momPct != null ? Number(momPct) : ((last - prev) / prev) * 100;
  if (pct > 3) return { word: "Up", arrow: "↑", tone: "ok", text: `Up ↑ (+${Math.round(pct)}%)` };
  if (pct < -3) return { word: "Down", arrow: "↓", tone: "danger", text: `Down ↓ (${Math.round(pct)}%)` };
  return { word: "Flat", arrow: "→", tone: "neutral", text: `Flat → (${Math.round(pct)}%)` };
}

export function derivePriorityBadge(stop) {
  const state = stop?.billing_state || "";
  const reasons = (stop?.reasons || []).join(" ").toLowerCase();
  if (state === "Lapsing" || reasons.includes("lapsing")) {
    return { label: "Lapsing", tone: "danger" };
  }
  if (reasons.includes("dropped")) {
    return { label: "Declining", tone: "danger" };
  }
  if (state === "Never billed" || state === "Dormant") {
    return { label: "Reactivate", tone: "warn" };
  }
  if (reasons.includes("growing")) {
    return { label: "Growing", tone: "ok" };
  }
  if (reasons.includes("ago") || reasons.includes("no effective visit")) {
    return { label: "Overdue", tone: "warn" };
  }
  return { label: `Tier ${stop?.tier || "C"}`, tone: "neutral" };
}

export function renderSparklineSvg(sparkline) {
  if (!Array.isArray(sparkline) || sparkline.length === 0) return "";
  const w = 300;
  const h = 68;
  const padX = 18;
  const padTop = 10;
  const padBot = 20;
  const vals = sparkline.map((s) => Number(s.value || 0));
  const maxV = Math.max(...vals, 1);
  const stepX = (w - padX * 2) / Math.max(1, vals.length - 1);

  const pts = vals.map((v, i) => {
    const x = padX + i * stepX;
    const y = padTop + (1 - v / maxV) * (h - padTop - padBot);
    return { x: Math.round(x * 10) / 10, y: Math.round(y * 10) / 10, label: formatMonthShort(sparkline[i].month), v };
  });

  const polyline = pts.map((p) => `${p.x},${p.y}`).join(" ");
  const circles = pts
    .map((p) => `<circle cx="${p.x}" cy="${p.y}" r="3.5" fill="var(--accent)"/>`)
    .join("");
  const labels = pts
    .map((p) => `<text x="${p.x}" y="${h - 4}" text-anchor="middle" font-size="10" fill="var(--text-muted)">${esc(p.label)}</text>`)
    .join("");

  return `<svg viewBox="0 0 ${w} ${h}" width="100%" height="72" role="img" aria-label="6-month billing trend">
    <polyline fill="none" stroke="var(--accent)" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" points="${polyline}"/>
    ${circles}
    ${labels}
  </svg>`;
}

export function formatLocationVerdict(locationStatus, distanceM) {
  switch (locationStatus) {
    case "verified":
      return {
        label: "Location verified",
        tone: "ok",
        detail: distanceM != null ? `Checked in ${Math.round(distanceM)} m from the shop.` : "Location verified.",
      };
    case "verified_ambiguous":
      return {
        label: "Confirm which shop",
        tone: "warn",
        detail: "Nearby shops share this location — tell us which one you are in to verify.",
      };
    case "unverified_far":
      return {
        label: "Could not verify (far)",
        tone: "warn",
        detail: `You seem to be ${Math.round(distanceM || 0)} m away. You can still continue.`,
      };
    case "unverified_no_gps_on_file":
      return {
        label: "No GPS on file for outlet",
        tone: "neutral",
        detail: "Our master data is missing coordinates for this shop — you can still continue.",
      };
    default:
      return {
        label: "Could not verify (no signal)",
        tone: "neutral",
        detail: "No accurate GPS signal — you can still continue.",
      };
  }
}

export function formatSamplePct(pct, n, minSample = 20) {
  if (n < minSample || pct == null) {
    return `Not enough data yet (n=${n})`;
  }
  return `${Number(pct).toFixed(1)}% (n=${n})`;
}
