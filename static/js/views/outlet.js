import { api } from "../api.js";
import {
  describeMomChange,
  esc,
  formatDayShort,
  formatInrFull,
  formatInrShort,
  formatLocationVerdict,
  renderSparklineSvg,
} from "../format.js";
import { getDevicePosition } from "../geo.js";
import { closeSheet, navigate, openSheet, showToast } from "../router.js";
import { getBeatSize, getDemoLocationChoice, isDemoMode, setDemoLocationChoice } from "../state.js";

function gpsMessage(res) {
  switch (res.gps_status) {
    case "ok":
      return `Checked in, you are ${Math.round(res.distance_to_outlet_m || 0)} m from the shop.`;
    case "far":
      return `You seem to be ${Math.round(res.distance_to_outlet_m || 0)} m away from this outlet. Recorded for review.`;
    case "outlet_has_no_gps":
      return "This outlet has no GPS on file. Your check-in location was recorded.";
    case "low_accuracy":
      return `GPS accuracy is low (${Math.round(res.checkin_accuracy_m || 0)} m). Check-in recorded.`;
    default:
      return "Location permission denied or timed out. Continuing without GPS.";
  }
}

export async function renderOutlet({ headerEl, mainEl, bdm, outletCode, onSyncUpdate }) {
  headerEl.innerHTML = `
    <div class="row" style="gap:8px">
      <a href="#/beat" class="btn-secondary btn-sm">← Beat</a>
      <div>
        <h1 class="header-title">Outlet Card</h1>
        <div class="header-sub">${esc(outletCode)}</div>
      </div>
    </div>
  `;
  mainEl.innerHTML = `<div class="stack"><div class="skeleton"></div><div class="skeleton"></div></div>`;

  try {
    const [{ data, fromCache }, beatRes] = await Promise.all([
      api.getOutlet(outletCode),
      api.getBeat(bdm.code, getBeatSize(), false).catch(() => ({ data: null })),
    ]);

    const s = data.snapshot;
    const id = s.identity;
    const perf = s.performance;
    const rel = s.relationship;
    const neighbours = data.neighbours || [];
    const beatStop = beatRes?.data?.stops?.find((x) => x.outlet_code === outletCode);
    const openVisitId = beatRes?.data?.today_progress?.open_visit_id || null;

    const mom = describeMomChange(perf.last_month_value, perf.prev_month_value, perf.mom_change_pct);
    const creditStr = id.is_cod ? "COD" : id.credit_days != null ? `${id.credit_days} days` : "Not recorded";
    const phoneHtml = id.phone
      ? `<a href="tel:${esc(id.phone)}" class="btn-ghost btn-sm" style="padding:0;min-height:auto">Call ${esc(id.phone)}</a>`
      : `<span class="muted">No phone on file</span>`;

    const perfHtml =
      id.billing_state === "Never billed"
        ? `<p style="margin:6px 0"><strong>Has not billed in 6 months.</strong></p>`
        : `
        <div class="row" style="align-items:baseline">
          <div class="big-num" title="${esc(formatInrFull(perf.last_month_value))}">${esc(formatInrShort(perf.last_month_value))}</div>
          <span class="badge badge-${mom.tone}">${esc(mom.text)}</span>
        </div>
        <div class="muted" style="margin-top:4px">
          Latest: ${perf.last_month_units} units vs Prev: ${perf.prev_month_units} units (${esc(formatInrShort(perf.prev_month_value))})
        </div>
        ${
          perf.asp_last_month != null || perf.asp_prev_month != null
            ? `<div class="muted" style="margin-top:4px">Product mix (ASP): ${perf.asp_prev_month != null ? esc(formatInrShort(perf.asp_prev_month)) : "—"} → ${perf.asp_last_month != null ? esc(formatInrShort(perf.asp_last_month)) : "—"}</div>`
            : ""
        }
        <div style="margin-top:10px">${renderSparklineSvg(perf.sparkline)}</div>
      `;

    const statusAlert = id.status_conflict
      ? `<div class="chip-warn" style="width:100%;margin-bottom:10px">Master data says ${esc(id.recorded_status)}, but billing is ${esc(id.billing_state)}.</div>`
      : "";

    const neighbourAlert = neighbours.length
      ? `<div class="chip-warn" style="width:100%;margin-bottom:10px">Other outlets nearby: ${neighbours.map((n) => `${esc(n.name)} (${n.distance_m != null ? Math.round(n.distance_m) + "m" : "same name"})`).join(", ")}. You will be asked which one you are at.</div>`
      : "";

    const lv = rel.last_effective_visit;
    const lvHtml = lv
      ? `${esc(formatDayShort(lv.visit_date))} · ${esc(lv.purpose)}${lv.remarks ? ` — "${esc(lv.remarks)}"` : ""}`
      : "No real conversation recorded";

    const reasonsHtml = beatStop?.reasons?.length
      ? `<div class="card">
           <h2 style="margin:0 0 6px;font-size:15px">Why this outlet today</h2>
           <ul class="reason-list">${beatStop.reasons.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>
         </div>`
      : "";

    mainEl.innerHTML = `
      ${fromCache ? `<div class="chip-warn" style="margin-bottom:10px">Showing saved copy (offline)</div>` : ""}
      <section class="card">
        <div class="row" style="align-items:flex-start">
          <div>
            <h2 style="margin:0;font-size:19px">${esc(id.name)}</h2>
            <div class="muted">${esc(id.type)} · ${esc(id.town)}</div>
          </div>
          <span class="badge badge-neutral">${esc(id.billing_state)}</span>
        </div>
        <div class="row wrap" style="margin-top:10px">
          <div><strong>Owner:</strong> ${esc(id.owner || "—")} · ${phoneHtml}</div>
          <div class="muted"><strong>Credit:</strong> ${esc(creditStr)}</div>
        </div>
      </section>

      ${statusAlert}
      ${neighbourAlert}

      <section class="card">
        <h2 style="margin:0 0 8px;font-size:15px">This month vs last month</h2>
        ${perfHtml}
      </section>

      ${reasonsHtml}

      <section class="card">
        <h2 style="margin:0 0 6px;font-size:15px">Relationship</h2>
        <div style="font-size:14px"><strong>Last real conversation:</strong> ${lvHtml}</div>
        <div class="muted" style="margin-top:6px">
          Failed attempts (30d): <strong>${(rel.recent_failed_attempts || []).length}</strong> ·
          Visits (30d / 90d): <strong>${rel.visits_last_30d} / ${rel.visits_last_90d}</strong>
        </div>
      </section>

      <div class="sticky-bar">
        ${
          openVisitId
            ? `<a href="#/visit/${esc(openVisitId)}" class="btn btn-block">Finish your open visit first</a>`
            : `<button type="button" class="btn btn-block" id="btn-start-checkin">Check in &amp; start visit</button>`
        }
      </div>
    `;

    document.getElementById("btn-start-checkin")?.addEventListener("click", () => {
      openCheckinSheet({ bdm, outletCode, outletName: id.name, beatStop, neighbours, onSyncUpdate });
    });
  } catch (err) {
    mainEl.innerHTML = `<div class="card"><p>${esc(err.message)}</p><a href="#/beat" class="btn btn-block">Back to beat</a></div>`;
  }
}

function openCheckinSheet({ bdm, outletCode, outletName, beatStop, neighbours, onSyncUpdate }) {
  const showDemo = isDemoMode();
  const currentDemo = getDemoLocationChoice();

  const demoHtml = showDemo
    ? `<div class="card" style="background:var(--accent-soft);border-color:var(--accent);margin-bottom:12px">
         <div style="font-weight:700;font-size:13px;margin-bottom:6px">Simulate location (Demo tool)</div>
         <select id="demo-geo-select" class="input">
           <option value="">Real browser GPS</option>
           <option value="exact" ${currentDemo === "exact" ? "selected" : ""}>At this outlet's exact location</option>
           <option value="neighbour" ${currentDemo === "neighbour" ? "selected" : ""}>At a neighbouring outlet</option>
           <option value="far" ${currentDemo === "far" ? "selected" : ""}>640 m away</option>
           <option value="denied" ${currentDemo === "denied" ? "selected" : ""}>No GPS / permission denied</option>
         </select>
       </div>`
    : "";

  const body = openSheet(
    `Check in — ${outletName}`,
    `${demoHtml}
     <div id="checkin-status" class="stack">
       <p class="muted">Finding your location…</p>
     </div>`
  );

  const selectEl = body.querySelector("#demo-geo-select");
  if (selectEl) {
    selectEl.addEventListener("change", () => {
      setDemoLocationChoice(selectEl.value);
      document.getElementById("demo-banner").hidden = !isDemoMode();
      runCheckin();
    });
  }

  async function runCheckin() {
    const statusEl = body.querySelector("#checkin-status");
    statusEl.innerHTML = `<p class="muted">Finding your location…</p>`;
    const pos = await getDevicePosition({
      outletLat: beatStop?.latitude ?? null,
      outletLon: beatStop?.longitude ?? null,
      neighbourLat: beatStop?.latitude ?? null,
      neighbourLon: beatStop?.longitude ?? null,
    });

    if (pos.denied && !getDemoLocationChoice()) {
      statusEl.innerHTML = `
        <p><strong>Location permission denied or timed out.</strong> Enable location in your browser settings, or continue without GPS.</p>
        <button type="button" class="btn btn-block" id="btn-cont-nogps">Continue without location</button>
      `;
      body.querySelector("#btn-cont-nogps").addEventListener("click", () => submitCheckin({ lat: null, lon: null, accuracy_m: null }));
      return;
    }

    await submitCheckin(pos);
  }

  async function submitCheckin(pos) {
    const statusEl = body.querySelector("#checkin-status");
    statusEl.innerHTML = `<p class="muted">Recording check-in${pos.accuracy_m != null ? ` (accuracy ${pos.accuracy_m} m)` : ""}…</p>`;
    const visitId = crypto.randomUUID();
    const payload = {
      id: visitId,
      bdm_code: bdm.code,
      outlet_code: outletCode,
      lat: pos.lat,
      lon: pos.lon,
      accuracy_m: pos.accuracy_m,
      client_time: new Date().toISOString(),
    };

    try {
      const { data, queued } = await api.checkin(payload, onSyncUpdate);
      if (queued) {
        showToast("Offline: check-in queued to sync");
        closeSheet();
        navigate(`#/visit/${visitId}`);
        return;
      }

      const nbList = data.nearby_neighbours || [];
      const locStatus = data.trust?.location_status || data.gps_status;
      const verdict = formatLocationVerdict(locStatus, data.distance_to_outlet_m);

      if (nbList.length > 0) {
        const options = [
          { code: outletCode, name: outletName, dist: data.distance_to_outlet_m },
          ...nbList.map((n) => ({ code: n.outlet_code, name: n.name, dist: n.distance_m })),
        ];
        const reqNote =
          locStatus === "verified_ambiguous"
            ? "Nearby shops share this location — tell us which one you are in to mark it verified."
            : "Which shop are you in?";
        statusEl.innerHTML = `
          <div class="badge badge-${verdict.tone}" style="padding:8px 12px;border-radius:8px">${esc(verdict.label)}</div>
          <div style="font-weight:700;margin-top:6px">${esc(reqNote)}</div>
          <div class="stack">
            ${options
              .map(
                (o, idx) => `
              <label class="radio-card">
                <input type="radio" name="confirmed_shop" value="${esc(o.code)}" ${idx === 0 && locStatus !== "verified_ambiguous" ? "checked" : ""} />
                <div>
                  <div style="font-weight:700">${esc(o.name)}</div>
                  <div class="muted">${esc(o.code)}${o.dist != null ? ` · ${Math.round(o.dist)} m` : ""}</div>
                </div>
              </label>`
              )
              .join("")}
          </div>
          <button type="button" class="btn btn-block" id="btn-confirm-shop">Confirm shop &amp; start visit</button>
        `;
        body.querySelector("#btn-confirm-shop").addEventListener("click", async () => {
          const picked = body.querySelector("input[name='confirmed_shop']:checked")?.value;
          if (!picked) {
            showToast("Please select which shop you are in");
            return;
          }
          try {
            await api.confirmOutlet(data.id, picked);
          } catch {}
          closeSheet();
          navigate(`#/visit/${data.id}`);
        });
      } else {
        statusEl.innerHTML = `
          <div class="badge badge-${verdict.tone}" style="padding:8px 12px;border-radius:8px">${esc(verdict.label)}</div>
          <p class="muted" style="margin:4px 0">${esc(verdict.detail)}</p>
          <button type="button" class="btn btn-block" id="btn-go-visit">Start visit</button>
        `;
        body.querySelector("#btn-go-visit").addEventListener("click", () => {
          closeSheet();
          navigate(`#/visit/${data.id}`);
        });
      }
    } catch (err) {
      statusEl.innerHTML = `<p style="color:var(--danger)">${esc(err.message)}</p>`;
    }
  }

  runCheckin();
}
