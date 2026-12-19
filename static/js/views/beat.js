import { api } from "../api.js";
import { derivePriorityBadge, esc, formatDayShort } from "../format.js";
import { closeSheet, navigate, openSheet } from "../router.js";
import { getBeatSize, isDemoMode, setBeatSize, setSavedBdm } from "../state.js";

function warningChips(stop) {
  const chips = [];
  if (stop.neighbour_warning) {
    chips.push(`<span class="chip-warn">Nearby outlet — confirm storefront</span>`);
  }
  for (const w of stop.data_warnings || []) {
    if (w === "no_gps") chips.push(`<span class="chip-warn">No GPS on file</span>`);
    else if (w === "missing_or_invalid_phone") chips.push(`<span class="chip-warn">No phone</span>`);
  }
  return chips.join(" ");
}

export async function renderBeat({ headerEl, mainEl, bdm }) {
  let size = getBeatSize();
  const demoTag = isDemoMode() ? `<span class="badge badge-accent">Demo</span>` : "";

  headerEl.innerHTML = `
    <div>
      <div class="row" style="justify-content:flex-start;gap:6px">
        <h1 class="header-title">Today's Beat</h1>
        ${demoTag}
      </div>
      <div class="header-sub">${esc(bdm.name)} · ${esc(bdm.territory)} · <button type="button" class="btn-ghost btn-sm" id="switch-bdm" style="padding:0;min-height:auto">Switch</button></div>
    </div>
    <div class="header-actions">
      <a href="#/summary" class="btn-secondary btn-sm">My day</a>
    </div>
  `;

  document.getElementById("switch-bdm")?.addEventListener("click", () => {
    setSavedBdm(null);
    navigate("#/");
  });

  mainEl.innerHTML = `<div class="stack"><div class="skeleton"></div><div class="skeleton"></div><div class="skeleton"></div></div>`;

  try {
    const { data, fromCache } = await api.getBeat(bdm.code, size, false);
    const prog = data.today_progress || { completed_count: 0, completed_visits: [] };
    const completedList = prog.completed_visits || [];
    const attempts = completedList.filter((v) => v.is_attempt);
    const doneConv = completedList.filter((v) => !v.is_attempt);
    const totalTarget = data.stops.length + completedList.length;

    const cacheNote = fromCache
      ? `<div class="chip-warn" style="margin-bottom:10px">Showing saved copy (offline)</div>`
      : "";

    const openBanner = prog.open_visit_id
      ? `<div class="card" style="border-color:var(--warn);background:var(--warn-soft)">
           <div class="row">
             <strong>You have an open visit</strong>
             <a href="#/visit/${esc(prog.open_visit_id)}" class="btn btn-sm">Resume</a>
           </div>
         </div>`
      : "";

    const stopsHtml = data.stops
      .map((s) => {
        const badge = derivePriorityBadge(s);
        const top2 = (s.reasons || []).slice(0, 2);
        const extra = (s.reasons || []).slice(2);
        const dist = s.distance_from_previous_km != null ? `${s.distance_from_previous_km.toFixed(1)} km` : "Start";
        const chips = warningChips(s);
        return `
        <article class="card" data-stop="${esc(s.outlet_code)}">
          <div class="row" style="align-items:flex-start">
            <div class="row" style="align-items:flex-start;gap:10px">
              <span class="rank-pill">${s.rank}</span>
              <div>
                <div style="font-weight:700;font-size:16px">${esc(s.name)}</div>
                <div class="muted">${esc(s.type)} · ${esc(dist)}</div>
              </div>
            </div>
            <span class="badge badge-${badge.tone}">${esc(badge.label)}</span>
          </div>
          <ul class="reason-list">
            ${top2.map((r) => `<li>${esc(r)}</li>`).join("")}
            ${extra.map((r) => `<li class="extra-reason" hidden>${esc(r)}</li>`).join("")}
          </ul>
          ${chips ? `<div class="row wrap" style="justify-content:flex-start;margin-top:8px">${chips}</div>` : ""}
          <div class="row" style="margin-top:12px">
            ${extra.length ? `<button type="button" class="btn-ghost btn-sm toggle-reasons" aria-expanded="false">More reasons</button>` : `<span></span>`}
            <a href="#/outlet/${esc(s.outlet_code)}" class="btn btn-sm">Open</a>
          </div>
        </article>`;
      })
      .join("");

    const doneSection = doneConv.length
      ? `<details class="card"><summary style="cursor:pointer;font-weight:600">Done today (${doneConv.length})</summary>
           <ul class="reason-list">${doneConv.map((v) => `<li>✓ ${esc(v.outlet_code)} — ${esc(v.outcome)}</li>`).join("")}</ul>
         </details>`
      : "";

    const retrySection = attempts.length
      ? `<details class="card"><summary style="cursor:pointer;font-weight:600;color:var(--warn)">Retry later (${attempts.length})</summary>
           <ul class="reason-list">${attempts.map((v) => `<li>↻ ${esc(v.outlet_code)} — ${esc(v.outcome)} (<a href="#/outlet/${esc(v.outlet_code)}">Open</a>)</li>`).join("")}</ul>
         </details>`
      : "";

    mainEl.innerHTML = `
      ${cacheNote}
      <div class="card">
        <div class="row">
          <div>
            <div class="muted">Planning date: <strong>${esc(formatDayShort(data.date))}</strong> (${esc(data.date)})</div>
            <div style="font-weight:700;font-size:17px;margin-top:2px">${prog.completed_count} of ${totalTarget} done</div>
          </div>
          <button type="button" class="btn-secondary btn-sm" id="btn-refresh">Refresh</button>
        </div>
        <div class="row wrap" style="margin-top:12px">
          <div class="row" style="gap:6px">
            <span class="muted">Beat size:</span>
            <button type="button" class="btn-icon btn-sm" id="size-dec" aria-label="Decrease beat size">−</button>
            <strong id="beat-size-val">${size}</strong>
            <button type="button" class="btn-icon btn-sm" id="size-inc" aria-label="Increase beat size">+</button>
          </div>
          <button type="button" class="btn-ghost btn-sm" id="btn-explain">Why these outlets?</button>
        </div>
      </div>
      ${openBanner}
      ${stopsHtml || `<div class="card"><p class="muted">No remaining stops for this beat.</p></div>`}
      ${doneSection}
      ${retrySection}
      <button type="button" class="btn-secondary btn-block" id="btn-unplanned">+ Add an unplanned visit</button>
    `;

    mainEl.querySelectorAll(".toggle-reasons").forEach((btn) => {
      btn.addEventListener("click", () => {
        const card = btn.closest("article");
        const expanded = btn.getAttribute("aria-expanded") === "true";
        card.querySelectorAll(".extra-reason").forEach((li) => (li.hidden = expanded));
        btn.setAttribute("aria-expanded", String(!expanded));
        btn.textContent = expanded ? "More reasons" : "Fewer reasons";
      });
    });

    document.getElementById("btn-refresh")?.addEventListener("click", () => renderBeat({ headerEl, mainEl, bdm }));
    document.getElementById("size-dec")?.addEventListener("click", () => {
      if (size > 4) { setBeatSize(size - 1); renderBeat({ headerEl, mainEl, bdm }); }
    });
    document.getElementById("size-inc")?.addEventListener("click", () => {
      if (size < 12) { setBeatSize(size + 1); renderBeat({ headerEl, mainEl, bdm }); }
    });

    document.getElementById("btn-explain")?.addEventListener("click", async () => {
      openSheet("Why these outlets?", `<div class="skeleton"></div>`);
      try {
        const { data: exp } = await api.getBeat(bdm.code, size, true);
        const rows = (exp.candidates || [])
          .map(
            (c) => `
          <div style="padding:8px 0;border-bottom:1px solid var(--border)">
            <div class="row">
              <strong>${esc(c.name)} (${esc(c.outlet_code)})</strong>
              <span class="badge ${c.selected ? "badge-ok" : "badge-neutral"}">${c.score} pts</span>
            </div>
            <div class="muted">Tier ${esc(c.tier)} · ${esc(c.billing_state)} · ${esc(c.exclusion_reason.replace(/_/g, " "))}</div>
          </div>`
          )
          .join("");
        openSheet("Why these outlets? (Top 20)", rows);
      } catch (e) {
        openSheet("Why these outlets?", `<p>${esc(e.message)}</p>`);
      }
    });

    document.getElementById("btn-unplanned")?.addEventListener("click", () => {
      const body = openSheet(
        "Add an unplanned visit",
        `<input type="search" id="search-outlet-input" class="input" placeholder="Search by name, owner, or code…" autocomplete="off" />
         <div id="search-results" class="stack" style="margin-top:12px"></div>`
      );
      const input = body.querySelector("#search-outlet-input");
      const resultsEl = body.querySelector("#search-results");
      let timer = null;
      const runSearch = async () => {
        try {
          const { data: res } = await api.searchOutlets(input.value, bdm.code);
          resultsEl.innerHTML = res.results.length
            ? res.results
                .map(
                  (o) => `
              <button type="button" class="bdm-card" data-code="${esc(o.outlet_code)}">
                <div>
                  <div style="font-weight:700">${esc(o.name)}</div>
                  <div class="muted">${esc(o.outlet_code)} · ${esc(o.owner)} · ${esc(o.billing_state)}</div>
                </div>
                <span class="badge badge-neutral">Open</span>
              </button>`
                )
                .join("")
            : `<p class="muted">No matching outlets in ${esc(bdm.territory)}.</p>`;
          resultsEl.querySelectorAll(".bdm-card").forEach((b) => {
            b.addEventListener("click", () => {
              closeSheet();
              navigate(`#/outlet/${b.dataset.code}`);
            });
          });
        } catch (err) {
          resultsEl.innerHTML = `<p class="muted">${esc(err.message)}</p>`;
        }
      };
      input.addEventListener("input", () => {
        clearTimeout(timer);
        timer = setTimeout(runSearch, 250);
      });
      input.focus();
      runSearch();
    });
  } catch (err) {
    mainEl.innerHTML = `
      <div class="card">
        <p>${esc(err.message)}</p>
        <button type="button" class="btn btn-block" id="retry-beat">Retry</button>
      </div>
    `;
    document.getElementById("retry-beat")?.addEventListener("click", () => renderBeat({ headerEl, mainEl, bdm }));
  }
}
