import { api } from "../api.js";
import { esc } from "../format.js";
import { closeSheet, navigate, openSheet, showToast } from "../router.js";
import { clearVisitDraft, getBeatSize, loadVisitDraft, saveVisitDraft } from "../state.js";

const OUTCOMES = [
  { value: "ordered", label: "Ordered" },
  { value: "will_order_later", label: "Will order later" },
  { value: "collected_payment", label: "Collected payment" },
  { value: "issue_raised", label: "Issue raised" },
  { value: "owner_unavailable", label: "Owner unavailable" },
  { value: "shop_closed", label: "Shop closed" },
  { value: "no_action", label: "No action" },
];

function formatTimer(checkinIso) {
  const start = new Date(checkinIso).getTime();
  const sec = Math.max(0, Math.floor((Date.now() - start) / 1000));
  const m = String(Math.floor(sec / 60)).padStart(2, "0");
  const s = String(sec % 60).padStart(2, "0");
  return `${m}:${s}`;
}

export async function renderVisit({ headerEl, mainEl, bdm, visitId, onSyncUpdate }) {
  headerEl.innerHTML = `
    <div>
      <h1 class="header-title">Visit Checklist</h1>
      <div class="header-sub" id="visit-timer">00:00</div>
    </div>
    <a href="#/beat" class="btn-secondary btn-sm">Beat</a>
  `;
  mainEl.innerHTML = `<div class="stack"><div class="skeleton"></div><div class="skeleton"></div></div>`;

  let timerInterval = null;

  try {
    const { data: visit } = await api.getVisit(visitId);
    const { data: outletData } = await api.getOutlet(visit.outlet_code);
    const checklist = outletData.checklist;
    const items = checklist.items || [];

    const draft = loadVisitDraft(visitId) || { step: 0, answers: {} };
    let activeIdx = Math.min(draft.step || 0, Math.max(0, items.length - 1));
    const answers = draft.answers || {};

    headerEl.querySelector(".header-title").textContent = visit.outlet_name || visit.outlet_code;
    const timerEl = document.getElementById("visit-timer");
    const updateTimer = () => {
      if (!document.body.contains(timerEl)) {
        clearInterval(timerInterval);
        return;
      }
      timerEl.textContent = `Elapsed ${formatTimer(visit.checkin_at)}`;
    };
    updateTimer();
    timerInterval = setInterval(updateTimer, 1000);

    function persistDraft() {
      saveVisitDraft(visitId, { step: activeIdx, answers });
    }

    function renderInput(item) {
      const val = answers[item.id];
      if (item.response_type === "pick-one-of-options") {
        const opts = item.options || [];
        return `<div class="row wrap" style="justify-content:flex-start;margin-top:8px">
          ${opts
            .map(
              (opt) => `<button type="button" class="option-chip" data-opt="${esc(opt)}" aria-pressed="${val === opt}">${esc(opt)}</button>`
            )
            .join("")}
        </div>`;
      }
      if (item.response_type === "yes/no") {
        return `<div class="row" style="justify-content:flex-start;margin-top:8px">
          <button type="button" class="option-chip" data-opt="Yes" aria-pressed="${val === "Yes"}">Yes</button>
          <button type="button" class="option-chip" data-opt="No" aria-pressed="${val === "No"}">No</button>
        </div>`;
      }
      if (item.response_type === "number") {
        const num = val != null ? Number(val) : 0;
        return `<div class="row" style="justify-content:flex-start;gap:10px;margin-top:8px">
          <button type="button" class="btn-icon" id="num-dec" aria-label="Decrease">−</button>
          <input type="number" min="0" class="input" id="num-input" value="${num}" style="max-width:120px;text-align:center" />
          <button type="button" class="btn-icon" id="num-inc" aria-label="Increase">+</button>
        </div>`;
      }
      if (item.response_type === "date") {
        return `<input type="date" class="input" id="date-input" value="${esc(val || "")}" style="margin-top:8px" />`;
      }
      return `<textarea class="textarea" id="note-input" placeholder="Short note…" style="margin-top:8px">${esc(val || "")}</textarea>`;
    }

    function renderStepper() {
      const pct = Math.round(((activeIdx + 1) / Math.max(1, items.length)) * 100);
      const cardsHtml = items
        .map((item, idx) => {
          const isOpen = idx === activeIdx;
          const isDone = answers[item.id] !== undefined && answers[item.id] !== "";
          if (!isOpen) {
            return `<button type="button" class="bdm-card step-header" data-step="${idx}" style="margin-bottom:8px;min-height:52px">
              <div>
                <div style="font-weight:700">${idx + 1}. ${esc(item.title)}</div>
                <div class="muted">${isDone ? `Answered: ${esc(answers[item.id])}` : "Tap to open"}</div>
              </div>
              <span class="badge ${isDone ? "badge-ok" : "badge-neutral"}">${isDone ? "✓" : "…"}</span>
            </button>`;
          }
          return `<section class="card" aria-current="step">
            <div class="row">
              <span class="badge badge-accent">Step ${idx + 1} of ${items.length}</span>
              <button type="button" class="btn-ghost btn-sm" id="btn-skip">Skip</button>
            </div>
            <h2 style="margin:8px 0 4px;font-size:17px">${esc(item.title)}</h2>
            <p style="margin:0 0 6px;font-size:14px">${esc(item.prompt)}</p>
            ${item.hint ? `<div class="chip-warn" style="margin-bottom:6px">${esc(item.hint)}</div>` : ""}
            ${renderInput(item)}
            <div class="row" style="margin-top:12px">
              ${idx > 0 ? `<button type="button" class="btn-secondary btn-sm" id="btn-prev">Previous</button>` : `<span></span>`}
              ${idx < items.length - 1 ? `<button type="button" class="btn btn-sm" id="btn-next">Next</button>` : `<button type="button" class="btn btn-sm" id="btn-open-finish">Finish visit</button>`}
            </div>
          </section>`;
        })
        .join("");

      mainEl.innerHTML = `
        <div class="progress-bar"><div class="progress-fill" style="width:${pct}%"></div></div>
        ${checklist.assumed ? `<div class="chip-warn" style="margin-bottom:10px">Multi-Yard checklist (${esc(checklist.assumption_note || "assumed")})</div>` : ""}
        ${cardsHtml}
        <div class="sticky-bar">
          <div class="row">
            <button type="button" class="btn-secondary" id="btn-quick-attempt" style="flex:1">Log attempt</button>
            <button type="button" class="btn" id="btn-finish-main" style="flex:2">Finish visit</button>
          </div>
        </div>
      `;

      const currItem = items[activeIdx];
      mainEl.querySelectorAll(".step-header").forEach((b) => {
        b.addEventListener("click", () => {
          activeIdx = parseInt(b.dataset.step, 10);
          persistDraft();
          renderStepper();
        });
      });

      mainEl.querySelectorAll(".option-chip").forEach((chip) => {
        chip.addEventListener("click", () => {
          answers[currItem.id] = chip.dataset.opt;
          persistDraft();
          renderStepper();
        });
      });

      const noteEl = document.getElementById("note-input");
      noteEl?.addEventListener("input", () => {
        answers[currItem.id] = noteEl.value;
        persistDraft();
      });

      const dateEl = document.getElementById("date-input");
      dateEl?.addEventListener("change", () => {
        answers[currItem.id] = dateEl.value;
        persistDraft();
      });

      const numEl = document.getElementById("num-input");
      numEl?.addEventListener("input", () => {
        answers[currItem.id] = Math.max(0, parseInt(numEl.value || "0", 10));
        persistDraft();
      });
      document.getElementById("num-dec")?.addEventListener("click", () => {
        answers[currItem.id] = Math.max(0, Number(answers[currItem.id] || 0) - 1);
        persistDraft();
        renderStepper();
      });
      document.getElementById("num-inc")?.addEventListener("click", () => {
        answers[currItem.id] = Number(answers[currItem.id] || 0) + 1;
        persistDraft();
        renderStepper();
      });

      document.getElementById("btn-prev")?.addEventListener("click", () => {
        activeIdx = Math.max(0, activeIdx - 1);
        persistDraft();
        renderStepper();
      });
      const advance = () => {
        if (activeIdx < items.length - 1) {
          activeIdx += 1;
          persistDraft();
          renderStepper();
        } else {
          openFinishSheet(false);
        }
      };
      document.getElementById("btn-next")?.addEventListener("click", advance);
      document.getElementById("btn-skip")?.addEventListener("click", advance);
      document.getElementById("btn-open-finish")?.addEventListener("click", () => openFinishSheet(false));
      document.getElementById("btn-finish-main")?.addEventListener("click", () => openFinishSheet(false));
      document.getElementById("btn-quick-attempt")?.addEventListener("click", () => openFinishSheet(true));
    }

    function openFinishSheet(attemptOnly) {
      const outcomeChoices = attemptOnly
        ? OUTCOMES.filter((o) => o.value === "shop_closed" || o.value === "owner_unavailable")
        : OUTCOMES;
      let selectedOutcome = attemptOnly ? "shop_closed" : "ordered";

      const body = openSheet(
        attemptOnly ? "Log failed attempt" : "Finish visit",
        `<div class="stack">
          <div style="font-weight:700">Outcome (required)</div>
          <div class="row wrap" style="justify-content:flex-start" id="outcome-chips">
            ${outcomeChoices
              .map(
                (o) => `<button type="button" class="option-chip" data-outcome="${o.value}" aria-pressed="${o.value === selectedOutcome}">${esc(o.label)}</button>`
              )
              .join("")}
          </div>
          <div id="order-fields" ${attemptOnly ? "hidden" : ""}>
            <label class="muted">Next order units</label>
            <input type="number" min="0" id="fin-units" class="input" placeholder="e.g. 10" />
            <label class="muted" style="display:block;margin-top:8px">Next order value (Rs)</label>
            <input type="number" min="0" id="fin-value" class="input" placeholder="e.g. 1200000" />
          </div>
          <div>
            <label class="muted">Follow-up date</label>
            <input type="date" id="fin-followup" class="input" />
          </div>
          <div>
            <label class="muted">Short note</label>
            <textarea id="fin-notes" class="textarea" placeholder="Key takeaway or commitment…"></textarea>
          </div>
          <button type="button" class="btn btn-block" id="btn-submit-complete">Save &amp; finish</button>
        </div>`
      );

      const orderFields = body.querySelector("#order-fields");
      body.querySelectorAll("[data-outcome]").forEach((btn) => {
        btn.addEventListener("click", () => {
          selectedOutcome = btn.dataset.outcome;
          body.querySelectorAll("[data-outcome]").forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
          orderFields.hidden = !(selectedOutcome === "ordered" || selectedOutcome === "will_order_later");
        });
      });

      const submitBtn = body.querySelector("#btn-submit-complete");
      submitBtn.addEventListener("click", async () => {
        submitBtn.disabled = true;
        submitBtn.textContent = "Saving…";

        const unitsRaw = body.querySelector("#fin-units")?.value;
        const valRaw = body.querySelector("#fin-value")?.value;
        const respList = attemptOnly
          ? []
          : Object.entries(answers)
              .filter(([, v]) => v !== "" && v !== undefined)
              .map(([item_id, value]) => ({ item_id, value }));

        const payload = {
          outcome: selectedOutcome,
          next_order_units: !orderFields.hidden && unitsRaw ? parseInt(unitsRaw, 10) : null,
          next_order_value: !orderFields.hidden && valRaw ? parseInt(valRaw, 10) : null,
          follow_up_date: body.querySelector("#fin-followup").value || null,
          notes: body.querySelector("#fin-notes").value.trim() || null,
          responses: respList,
        };

        try {
          const { data: compData, queued } = await api.completeVisit(visitId, payload, onSyncUpdate);
          clearVisitDraft(visitId);
          clearInterval(timerInterval);
          closeSheet();

          let nextStopHtml = "";
          try {
            const { data: beat } = await api.getBeat(bdm.code, getBeatSize(), false);
            const next = beat.stops?.[0];
            if (next) {
              const d = next.distance_from_previous_km != null ? ` (${next.distance_from_previous_km.toFixed(1)} km)` : "";
              nextStopHtml = `<a href="#/outlet/${esc(next.outlet_code)}" class="btn btn-block" style="margin-bottom:8px">Next stop: ${esc(next.name)}${esc(d)}</a>`;
            }
          } catch {}

          const trust = compData?.trust;
          const warnFlags = (trust?.flags || []).filter((f) => f.severity === "warn" || f.severity === "high");
          const flagsHtml = warnFlags.length
            ? `<div class="card" style="margin-top:12px">
                 <div style="font-weight:700;margin-bottom:6px">Add context for your manager (optional)</div>
                 ${warnFlags
                   .map(
                     (f) => `
                   <div style="padding:8px 0;border-top:1px solid var(--border)">
                     <div class="badge badge-${f.severity === "high" ? "danger" : "warn"}">${esc(f.code.replace(/_/g, " "))}</div>
                     <div class="muted" style="margin:4px 0">${esc(f.message)}</div>
                     <div class="row" style="gap:6px">
                       <input type="text" maxlength="200" class="input reason-input" data-code="${esc(f.code)}" placeholder="e.g. GPS weak inside mall…" value="${esc(f.bdm_reason || "")}" />
                       <button type="button" class="btn-secondary btn-sm save-reason" data-code="${esc(f.code)}">Save</button>
                     </div>
                   </div>`
                   )
                   .join("")}
               </div>`
            : "";

          mainEl.innerHTML = `
            <div class="card">
              <div class="badge badge-ok" style="margin-bottom:8px">✓ ${queued ? "Saved offline (queued)" : "Visit completed"}</div>
              <h2 style="margin:0 0 6px">${esc(visit.outlet_name || visit.outlet_code)}</h2>
              ${trust ? `<p style="margin:4px 0;font-weight:600">${esc(trust.headline)}</p>` : ""}
              <p class="muted">Outcome: ${esc(selectedOutcome.replace(/_/g, " "))}</p>
              <div style="margin-top:14px">
                ${nextStopHtml}
                <a href="#/beat" class="btn-secondary btn-block">Back to beat</a>
              </div>
            </div>
            ${flagsHtml}
          `;

          mainEl.querySelectorAll(".save-reason").forEach((btn) => {
            btn.addEventListener("click", async () => {
              const code = btn.dataset.code;
              const inp = mainEl.querySelector(`.reason-input[data-code="${code}"]`);
              const val = (inp?.value || "").trim();
              if (!val) return;
              try {
                await api.addFlagReason(visitId, code, val);
                btn.textContent = "Saved ✓";
                btn.disabled = true;
                showToast("Reason saved");
              } catch (e) {
                showToast(e.message);
              }
            });
          });
          showToast(queued ? "Queued for sync" : "Visit saved");
        } catch (err) {
          submitBtn.disabled = false;
          submitBtn.textContent = "Save & finish";
          showToast(err.message);
        }
      });
    }

    renderStepper();
  } catch (err) {
    mainEl.innerHTML = `<div class="card"><p>${esc(err.message)}</p><a href="#/beat" class="btn btn-block">Back to beat</a></div>`;
  }
}
