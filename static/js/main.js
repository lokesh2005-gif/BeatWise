import { startQueueSync } from "./queue.js";
import { closeSheet, navigate, parseRoute } from "./router.js";
import { getSavedBdm, isDemoMode } from "./state.js";
import { renderBeat } from "./views/beat.js";
import { renderOutlet } from "./views/outlet.js";
import { renderPicker } from "./views/picker.js";
import { renderSummary } from "./views/summary.js";
import { renderVisit } from "./views/visit.js";

const headerEl = document.getElementById("app-header");
const mainEl = document.getElementById("app-main");
const syncBanner = document.getElementById("sync-banner");
const demoBanner = document.getElementById("demo-banner");

function updateSyncBanner({ online, pending }) {
  if (!online && pending > 0) {
    syncBanner.textContent = `Offline — ${pending} change${pending === 1 ? "" : "s"} waiting to sync`;
    syncBanner.className = "sync-banner";
    syncBanner.hidden = false;
  } else if (pending > 0) {
    syncBanner.textContent = `${pending} change${pending === 1 ? "" : "s"} waiting to sync`;
    syncBanner.className = "sync-banner";
    syncBanner.hidden = false;
  } else if (!online) {
    syncBanner.textContent = "Offline — showing saved data";
    syncBanner.className = "sync-banner";
    syncBanner.hidden = false;
  } else {
    syncBanner.hidden = true;
  }
}

document.getElementById("sheet-close")?.addEventListener("click", closeSheet);
document.getElementById("sheet-root")?.addEventListener("click", (e) => {
  if (e.target.id === "sheet-root") closeSheet();
});

const triggerSync = startQueueSync(updateSyncBanner);

async function render() {
  demoBanner.hidden = !isDemoMode();
  const route = parseRoute();
  const bdm = getSavedBdm();

  if (route.name === "picker") {
    if (bdm && window.location.hash === "") {
      navigate("#/beat");
      return;
    }
    await renderPicker({ headerEl, mainEl });
    return;
  }

  if (!bdm) {
    navigate("#/");
    return;
  }

  if (route.name === "beat") {
    await renderBeat({ headerEl, mainEl, bdm });
  } else if (route.name === "outlet") {
    await renderOutlet({ headerEl, mainEl, bdm, outletCode: route.params.outletCode, onSyncUpdate: updateSyncBanner });
  } else if (route.name === "visit") {
    await renderVisit({ headerEl, mainEl, bdm, visitId: route.params.visitId, onSyncUpdate: updateSyncBanner });
  } else if (route.name === "summary") {
    await renderSummary({ headerEl, mainEl, bdm });
  }
  triggerSync();
}

window.addEventListener("hashchange", render);
render();
