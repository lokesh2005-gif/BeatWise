import { esc, formatSamplePct } from "../format.js";

const TIER_COLORS = {
  A: "#0f5c4d",
  B: "#2ea88d",
  C: "#fdb022",
  D: "#b42318",
};

function renderTierBarSvg(rows) {
  const w = 540;
  const rowH = 38;
  const h = rows.length * rowH + 34;
  const barX = 150;
  const barW = 280;

  const bars = rows
    .map((r, idx) => {
      const y = idx * rowH + 8;
      if (!r.dist.enough_data) {
        return `<text x="0" y="${y + 18}" font-size="12" fill="var(--text)">${esc(r.label)}</text>
          <text x="${barX}" y="${y + 18}" font-size="12" fill="var(--text-muted)">Not enough app data yet (n=${r.dist.n})</text>`;
      }
      let curX = barX;
      const segs = ["A", "B", "C", "D"]
        .map((t) => {
          const pct = r.dist.pcts[t] || 0;
          const sw = (pct / 100) * barW;
          const rect = `<rect x="${curX.toFixed(1)}" y="${y + 4}" width="${sw.toFixed(1)}" height="20" fill="${TIER_COLORS[t]}"><title>Tier ${t}: ${pct}%</title></rect>`;
          curX += sw;
          return rect;
        })
        .join("");
      const abPct = ((r.dist.pcts.A || 0) + (r.dist.pcts.B || 0)).toFixed(0);
      return `<text x="0" y="${y + 18}" font-size="12" fill="var(--text)">${esc(r.label)}</text>
        ${segs}
        <text x="${barX + barW + 8}" y="${y + 18}" font-size="11" fill="var(--text-muted)">A+B ${abPct}% (n=${r.dist.n})</text>`;
    })
    .join("");

  const legend = ["A (Top 20%)", "B (Next 30%)", "C (Lower)", "D (Never billed)"]
    .map((lbl, i) => {
      const k = lbl[0];
      const lx = i * 130;
      return `<rect x="${lx}" y="${h - 18}" width="10" height="10" fill="${TIER_COLORS[k]}" rx="2"/>
        <text x="${lx + 14}" y="${h - 9}" font-size="11" fill="var(--text-muted)">${esc(lbl)}</text>`;
    })
    .join("");

  return `<svg viewBox="0 0 ${w} ${h}" width="100%" role="img" aria-label="Visit share by outlet value tier">${bars}${legend}</svg>`;
}

async function fetchJson(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}

async function init() {
  const root = document.getElementById("mgr-root");
  const demoBanner = document.getElementById("mgr-demo-banner");

  try {
    const [trustSum, timeAlloc, clustersRes, fixes] = await Promise.all([
      fetchJson("/api/manager/trust-summary"),
      fetchJson("/api/manager/time-allocation"),
      fetchJson("/api/manager/neighbour-clusters"),
      fetchJson("/api/manager/master-data-fixes"),
    ]);

    demoBanner.hidden = !trustSum.has_demo_data;

    const bdmRowsHtml = trustSum.bdms
      .map(
        (b) => `
      <tr class="clickable" data-bdm="${esc(b.bdm_code)}">
        <td><strong>${esc(b.name)}</strong><div class="muted">${esc(b.territory)}</div></td>
        <td>${b.visits}</td>
        <td>${formatSamplePct(b.verified_pct, b.visits, 1)}</td>
        <td>${formatSamplePct(b.conversation_pct, b.visits, 1)}</td>
        <td>${b.attempts}</td>
        <td><span class="badge badge-danger">${b.flags.high}</span> <span class="badge badge-warn">${b.flags.warn}</span></td>
      </tr>`
      )
      .join("");

    const chartRows = [
      { label: "Old log (May 2026)", dist: timeAlloc.old_log_monthly["2026-05"] },
      { label: "Old log (Jun 2026)", dist: timeAlloc.old_log_monthly["2026-06"] },
      { label: "Old log (Jul 2026)", dist: timeAlloc.old_log_monthly["2026-07"] },
      { label: "New app visits", dist: timeAlloc.app_visits },
      { label: "Planner target mix", dist: timeAlloc.planner_mix },
    ];

    const clustersHtml = (clustersRes.clusters || [])
      .slice(0, 12)
      .map(
        (c) => `
      <div style="padding:8px 0;border-bottom:1px solid var(--border)">
        <div class="muted">${esc(c.town)} · ${Math.round(c.distance_m)} m (${esc(c.reason)})</div>
        ${c.outlets
          .map(
            (o) => `<div class="row" style="font-size:13px"><span>${esc(o.name)} (${esc(o.outlet_code)})</span><span>${o.visits} visits (${o.explicitly_confirmed} confirmed)</span></div>`
          )
          .join("")}
      </div>`
      )
      .join("");

    root.innerHTML = `
      <div class="stack">
        <section class="card">
          <h2 style="margin:0 0 8px;font-size:17px">1. Who is being visited, and was it real?</h2>
          <p class="muted" style="margin:0 0 10px">Click a BDM row to inspect individual visits, flags, and BDM explanations.</p>
          <div style="overflow-x:auto">
            <table>
              <thead><tr><th>BDM</th><th>Visits</th><th>Loc verified</th><th>Real conv</th><th>Attempts</th><th>Flags (H / W)</th></tr></thead>
              <tbody>${bdmRowsHtml}</tbody>
            </table>
          </div>
          <div id="bdm-drilldown" style="margin-top:12px"></div>
        </section>

        <section class="card">
          <h2 style="margin:0 0 8px;font-size:17px">2. Is time going to outlets that matter?</h2>
          <div class="muted" style="margin-bottom:8px">
            Visits vs 6-month billing correlation — Old log: <strong>${timeAlloc.correlations.old_log ?? "n/a"}</strong> ·
            App visits: <strong>${timeAlloc.correlations.app_visits ?? `not enough data (n=${timeAlloc.app_visits.n})`}</strong>
          </div>
          ${renderTierBarSvg(chartRows)}
        </section>

        <section class="card">
          <h2 style="margin:0 0 8px;font-size:17px">3. Which outlet was it? (Neighbour clusters ≤50 m)</h2>
          ${clustersHtml || `<p class="muted">No physical neighbour clusters found.</p>`}
        </section>
      </div>

      <aside class="stack">
        <section class="card">
          <h2 style="margin:0 0 8px;font-size:16px">Master data to fix</h2>
          <div style="font-weight:700;font-size:13px;margin-top:8px">Visited outlets missing GPS (${fixes.visited_no_gps.length})</div>
          <ul class="reason-list">
            ${fixes.visited_no_gps.slice(0, 8).map((o) => `<li>${esc(o.outlet_name)} (${esc(o.outlet_code)}, ${esc(o.town)}) — ${o.hist_visits + o.app_visits} visits</li>`).join("")}
          </ul>
          <div style="font-weight:700;font-size:13px;margin-top:12px">Identical-coordinate duplicates (${fixes.identical_coord_duplicates.length} pairs)</div>
          <ul class="reason-list">
            ${fixes.identical_coord_duplicates.slice(0, 6).map((d) => `<li>${esc(d.outlet_code)} (${esc(d.name_1)}) = ${esc(d.neighbour_code)} (${esc(d.name_2)})</li>`).join("")}
          </ul>
          <div style="font-weight:700;font-size:13px;margin-top:12px">Status vs billing contradictions (${fixes.status_billing_contradictions.length})</div>
          <ul class="reason-list">
            ${fixes.status_billing_contradictions.slice(0, 6).map((c) => `<li>${esc(c.outlet_code)} (${esc(c.outlet_name)}): ${esc(c.recorded_status)} vs ${esc(c.billing_state)}</li>`).join("")}
          </ul>
        </section>
      </aside>
    `;

    root.querySelectorAll("tr[data-bdm]").forEach((tr) => {
      tr.addEventListener("click", async () => {
        const code = tr.dataset.bdm;
        const drill = document.getElementById("bdm-drilldown");
        drill.innerHTML = `<div class="skeleton"></div>`;
        try {
          const data = await fetchJson(`/api/manager/bdms/${encodeURIComponent(code)}/visits`);
          drill.innerHTML = `
            <div style="font-weight:700;margin-bottom:6px">${esc(data.bdm.name)} (${esc(data.bdm.territory)}) — ${data.visits.length} visits</div>
            ${data.visits
              .slice(0, 15)
              .map(
                (v) => `
              <div style="padding:8px 0;border-top:1px solid var(--border);font-size:13px">
                <div class="row">
                  <strong>${esc(v.outlet_name)} (${esc(v.outlet_code)})</strong>
                  <span class="badge badge-neutral">Trust ${v.trust_score ?? "—"}</span>
                </div>
                <div class="muted">${esc(v.headline || v.outcome || "open")}</div>
                ${(v.flags || [])
                  .map(
                    (f) => `<div style="margin-top:4px"><span class="badge badge-${f.severity === "high" ? "danger" : f.severity === "warn" ? "warn" : "neutral"}">${esc(f.code)}</span> ${esc(f.message)}${f.bdm_reason ? ` — <strong>BDM note:</strong> "${esc(f.bdm_reason)}"` : ""}</div>`
                  )
                  .join("")}
              </div>`
              )
              .join("")}
          `;
        } catch (err) {
          drill.innerHTML = `<p class="muted">${esc(err.message)}</p>`;
        }
      });
    });
  } catch (err) {
    root.innerHTML = `<div class="card"><p>${esc(err.message)}</p></div>`;
  }
}

init();
