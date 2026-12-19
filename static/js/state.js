/** Persistent localStorage state helpers for BeatWise. */

const KEYS = {
  bdm: "beatwise.bdm",
  beatSize: "beatwise.beatSize",
  demoGeo: "beatwise.demoGeo",
  cachePrefix: "beatwise.cache.",
  draftPrefix: "beatwise.draft.",
};

export function getSavedBdm() {
  try {
    const raw = localStorage.getItem(KEYS.bdm);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function setSavedBdm(bdm) {
  if (!bdm) {
    localStorage.removeItem(KEYS.bdm);
    return;
  }
  localStorage.setItem(KEYS.bdm, JSON.stringify(bdm));
}

export function getBeatSize() {
  const v = parseInt(localStorage.getItem(KEYS.beatSize) || "8", 10);
  return Number.isFinite(v) ? Math.min(12, Math.max(4, v)) : 8;
}

export function setBeatSize(size) {
  localStorage.setItem(KEYS.beatSize, String(Math.min(12, Math.max(4, size))));
}

export function isDemoMode() {
  return new URLSearchParams(window.location.search).get("demo") === "1" || localStorage.getItem(KEYS.demoGeo) != null;
}

export function getDemoLocationChoice() {
  return localStorage.getItem(KEYS.demoGeo) || "";
}

export function setDemoLocationChoice(choice) {
  if (!choice) localStorage.removeItem(KEYS.demoGeo);
  else localStorage.setItem(KEYS.demoGeo, choice);
}

export function saveCache(key, data) {
  try {
    localStorage.setItem(KEYS.cachePrefix + key, JSON.stringify({ ts: Date.now(), data }));
  } catch {
    // Ignore storage quota errors
  }
}

export function loadCache(key) {
  try {
    const raw = localStorage.getItem(KEYS.cachePrefix + key);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function saveVisitDraft(visitId, draft) {
  try {
    localStorage.setItem(KEYS.draftPrefix + visitId, JSON.stringify(draft));
  } catch {}
}

export function loadVisitDraft(visitId) {
  try {
    const raw = localStorage.getItem(KEYS.draftPrefix + visitId);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function clearVisitDraft(visitId) {
  localStorage.removeItem(KEYS.draftPrefix + visitId);
}
