import { api } from "../api.js";
import { esc, formatDurationMin, formatInrFull, formatInrShort } from "../format.js";
import { openSheet } from "../router.js";

function visitStateBadge(v) {
  if (v.status !== "completed") return { label: "Open", tone: "accent", icon: "…" };
  if (v.is_attempt) return { label: "Attempt", tone: "warn", icon: "↻" };
  if ((v.needs_reason_count || 0) > 0) return { label: "Needs a reason", tone: "warn", icon: "!" };
  if (v.location_status === "verified" && v.conversation_status === "conversation") {
    return { label: "Verified conversation", tone: "ok", icon: "✓" };
  }
  return { label: v.conversation_status === "too_short" ? "Short visit" : "Logged", tone: "neutral", icon: "•" };
}

export async function renderSummary({ headerEl, mainEl, bdm }) {
  headerEl.innerHTML = `
    <div class="row" style="gap:8px">
      <a href="#/beat" class="btn-secondary btn-sm">← Beat</a>
      <div>
        <h1 class="header-title">My Day</h1>
        <div class="header-sub">${esc(bdm.name)} · ${esc(bdm.territory)}</div>
      </div>
    </div>
    <button type="button" class="btn-icon btn-sm" id="btn-trust-help" aria-label="What does verified mean?">ⓘ</button>
  `;

  document.getElementById("btn-trust-help")?.addEventListener("click", () => {
    openSheet(
      "About Location & Visit Checks",
      `<div class="stack">
         <p><strong>What "Location verified" means:</strong> Your phone reported a GPS position within 150 m of the outlet with accuracy ≤ 100 m (and for wall-sharing neighbours, you confirmed which shop you were in).</p>
         <p><strong>What it does not mean:</strong> It is not proof against a deliberately spoofed GPS or someone else carrying the phone.</p>
         <p><strong>Nothing blocks your work:</strong> Weak indoor signal, missing master GPS, or distant coordinates are only flagged so you can add a quick note.</p>
       </div>`
    );
  });

  mainEl.innerHTML = `<div class="stack"><div class="skeleton"></div><div class="skeleton"></div></div>`;

  try {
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
    const needsReasonTotal = visits.reduce((acc, v) => acc + (v.needs_reason_count || 0), 0);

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
        ${needsReasonTotal > 0 ? `<div class="chip-warn" style="margin-top:10px">${needsReasonTotal} flag${needsReasonTotal === 1 ? "" : "s"} need a quick reason</div>` : ""}
      </div>

      <h2 style="font-size:15px;margin:12px 0 8px">Today's visits (${visits.length})</h2>
      ${
        visits.length
          ? visits
              .map((v) => {
                const st = visitStateBadge(v);
                return `
            <div class="card">
              <div class="row">
                <strong>${esc(v.outlet_name || v.outlet_code)}</strong>
                <span class="badge badge-${st.tone}">${st.icon} ${esc(st.label)}</span>
              </div>
              <div class="muted" style="margin-top:4px">
                ${esc(v.headline || v.outcome || v.status)} · ${esc(formatDurationMin(v.duration_seconds))}
              </div>
            </div>`;
              })
              .join("")
          : `<div class="card"><p class="muted">No visits logged yet today.</p></div>`
      }
    `;
  } catch (err) {
    mainEl.innerHTML = `<div class="card"><p>${esc(err.message)}</p><a href="#/beat" class="btn btn-block">Back to beat</a></div>`;
  }
}
