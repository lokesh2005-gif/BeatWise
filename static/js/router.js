/** Hash-based router, bottom sheet, and toast helpers. */

export function parseRoute() {
  const hash = window.location.hash || "#/";
  const path = hash.replace(/^#/, "") || "/";
  const parts = path.split("/").filter(Boolean);
  if (parts.length === 0) return { name: "picker", params: {} };
  if (parts[0] === "beat") return { name: "beat", params: {} };
  if (parts[0] === "summary") return { name: "summary", params: {} };
  if (parts[0] === "outlet" && parts[1]) return { name: "outlet", params: { outletCode: parts[1] } };
  if (parts[0] === "visit" && parts[1]) return { name: "visit", params: { visitId: parts[1] } };
  return { name: "picker", params: {} };
}

export function navigate(hash) {
  if (window.location.hash === hash) {
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  } else {
    window.location.hash = hash;
  }
}

export function openSheet(title, htmlOrNode) {
  const root = document.getElementById("sheet-root");
  const titleEl = document.getElementById("sheet-title");
  const bodyEl = document.getElementById("sheet-body");
  titleEl.textContent = title;
  if (typeof htmlOrNode === "string") {
    bodyEl.innerHTML = htmlOrNode;
  } else {
    bodyEl.replaceChildren(htmlOrNode);
  }
  root.hidden = false;
  return bodyEl;
}

export function closeSheet() {
  const root = document.getElementById("sheet-root");
  root.hidden = true;
  document.getElementById("sheet-body").innerHTML = "";
}

let toastTimer = null;
export function showToast(msg) {
  const el = document.getElementById("toast-root");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    el.hidden = true;
  }, 2800);
}
