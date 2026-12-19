import { api } from "../api.js";
import { esc } from "../format.js";
import { navigate } from "../router.js";
import { setSavedBdm } from "../state.js";

export async function renderPicker({ headerEl, mainEl }) {
  headerEl.innerHTML = `
    <div>
      <h1 class="header-title">BeatWise</h1>
      <div class="header-sub">Select your profile</div>
    </div>
  `;
  mainEl.innerHTML = `<div class="stack"><div class="skeleton"></div><div class="skeleton"></div><div class="skeleton"></div></div>`;

  try {
    const { data } = await api.getBdms();
    const cards = data.bdms
      .map(
        (b) => `
      <button type="button" class="bdm-card" data-code="${esc(b.code)}">
        <div>
          <div style="font-weight:700;font-size:16px">${esc(b.name)}</div>
          <div class="muted">${esc(b.territory)} · ${b.outlet_count} outlets</div>
        </div>
        <span class="badge badge-accent">${esc(b.code)}</span>
      </button>`
      )
      .join("");

    mainEl.innerHTML = `
      <div class="stack">${cards}</div>
      <p class="muted" style="text-align:center;margin-top:16px">Demo: no login</p>
    `;

    mainEl.querySelectorAll(".bdm-card").forEach((btn) => {
      btn.addEventListener("click", () => {
        const bdm = data.bdms.find((x) => x.code === btn.dataset.code);
        setSavedBdm(bdm);
        navigate("#/beat");
      });
    });
  } catch (err) {
    mainEl.innerHTML = `
      <div class="card">
        <p>${esc(err.message)}</p>
        <button type="button" class="btn btn-block" id="retry-bdms">Retry</button>
      </div>
    `;
    document.getElementById("retry-bdms")?.addEventListener("click", () => renderPicker({ headerEl, mainEl }));
  }
}
