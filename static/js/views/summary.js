import { api } from "../api.js";
import { esc, formatDurationMin, formatInrFull, formatInrShort } from "../format.js";

export async function renderSummary({ headerEl, mainEl, bdm }) {
  headerEl.innerHTML = `
    <div class="row" style="gap:8px">
      <a href="#/beat" class="btn-secondary btn-sm">← Beat</a>
      <div>
        <h1 class="header-title">My Day</h1>
        <div class="header-sub">${esc(bdm.name)} · ${esc(bdm.territory)}</div>
      </div>
    </div>
  `;
  mainEl.innerHTML = `<div class="stack"><div class="skeleton"></div><div class="skeleton"></div></div>`;

  try {
    // Query both planning date and today's UTC date so live wall-clock visits show up seamlessly
    const todayUtc = new Date().toISOString().slice(0, 10);
    const [{ data: sumPlan }, { data: sumToday }, { data: visitsPlan }, { data: visitsToday }] = await Promise.all([
      api.getDaySummary(bdm.code),
      api.getDaySummary(bdm.code, todayUtc).catch(() => ({ data: null })),
      api.getVisits(bdm.code),
      api.getVisits(bdm.code, todayUtc).catch(() => ({ data: { visits: [] } })),
    ]);

    const useToday = sumToday && sumToday.visited > 0 && sumPlan.visited === 0;
    const sum = useToday ? sumToday : sumPlan;
    const visits = (useToday ? visitsToday.visits : visitsPlan.visits) || [];

    const conv = sum.completed_with_conversation || 0;
    const fieldMins = Math.round((sum.time_in_field_seconds || 0) / 60);

    mainEl.innerHTML = `
      <div class="card">
        <div style="font-weight:700;font-size:17px">Nice work, ${conv} real conversation${conv === 1 ? "" : "s"} today</div>
        <div class="muted" style="margin-top:2px">Date: ${esc(sum.date)}</div>
        <div class="row wrap" style="margin-top:14px;gap:12px">
          <div><div class="big-num">${sum.completed}</div><div class="muted">Completed</div></div>
          <div><div class="big-num">${sum.attempts}</div><div class="muted">Attempts</div></div>
          <div><div class="big-num" title="${esc(formatInrFull(sum.orders_captured.value))}">${esc(formatInrShort(sum.orders_captured.value))}</div><div class="muted">${sum.orders_captured.units} units ordered</div></div>
          <div><div class="big-num">${fieldMins}m</div><div class="muted">In field</div></div>
        </div>
      </div>

      <h2 style="font-size:15px;margin:12px 0 8px">Today's visits (${visits.length})</h2>
      ${
        visits.length
          ? visits
              .map(
                (v) => `
            <div class="card">
              <div class="row">
                <strong>${esc(v.outlet_name || v.outlet_code)}</strong>
                <span class="badge ${v.status === "completed" ? (v.is_attempt ? "badge-warn" : "badge-ok") : "badge-accent"}">${esc(v.outcome || v.status)}</span>
              </div>
              <div class="muted" style="margin-top:4px">
                Duration: ${esc(formatDurationMin(v.duration_seconds))} · GPS: ${esc(v.gps_status)}
              </div>
            </div>`
              )
              .join("")
          : `<div class="card"><p class="muted">No visits logged yet today.</p></div>`
      }
    `;
  } catch (err) {
    mainEl.innerHTML = `<div class="card"><p>${esc(err.message)}</p><a href="#/beat" class="btn btn-block">Back to beat</a></div>`;
  }
}
