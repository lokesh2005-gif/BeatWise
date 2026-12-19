/** API client with read caching and offline-queued writes. */

import { enqueueItem, readQueue } from "./queue.js";
import { loadCache, saveCache } from "./state.js";

export class ApiClientError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function fetchJson(url, cacheKey = null) {
  try {
    const res = await fetch(url);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const err = data?.error || {};
      throw new ApiClientError(res.status, err.code || "api_error", err.message || `Request failed (${res.status})`);
    }
    if (cacheKey) saveCache(cacheKey, data);
    return { data, fromCache: false };
  } catch (err) {
    if (err instanceof ApiClientError) throw err;
    if (cacheKey) {
      const cached = loadCache(cacheKey);
      if (cached) return { data: cached.data, fromCache: true, cachedAt: cached.ts };
    }
    throw new ApiClientError(0, "network_error", "Could not reach server. Check your connection and retry.");
  }
}

async function postJsonOrQueue(url, body, queueId, onSyncUpdate) {
  try {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({}));
    if (res.status >= 500) {
      throw new Error("Server error");
    }
    if (!res.ok) {
      const err = data?.error || {};
      throw new ApiClientError(res.status, err.code || "api_error", err.message || `Request failed (${res.status})`);
    }
    return { data, queued: false };
  } catch (err) {
    if (err instanceof ApiClientError) throw err;
    const pending = enqueueItem({ id: queueId, url, method: "POST", body });
    onSyncUpdate?.({ online: navigator.onLine, pending });
    return { data: null, queued: true, pending };
  }
}

export const api = {
  getBdms: () => fetchJson("/api/bdms", "bdms"),
  getBeat: (bdmCode, size, explain = false) =>
    fetchJson(
      `/api/bdms/${encodeURIComponent(bdmCode)}/beat?size=${size}&explain=${explain}`,
      explain ? null : `beat.${bdmCode}.${size}`
    ),
  getOutlet: (outletCode) => fetchJson(`/api/outlets/${encodeURIComponent(outletCode)}`, `outlet.${outletCode}`),
  searchOutlets: (q, bdmCode) =>
    fetchJson(`/api/outlets/search?q=${encodeURIComponent(q)}&bdm_code=${encodeURIComponent(bdmCode)}&limit=15`),
  getDaySummary: (bdmCode, date) =>
    fetchJson(`/api/bdms/${encodeURIComponent(bdmCode)}/day-summary${date ? `?date=${encodeURIComponent(date)}` : ""}`, `summary.${bdmCode}`),
  getVisits: (bdmCode, date) =>
    fetchJson(`/api/visits?bdm_code=${encodeURIComponent(bdmCode)}${date ? `&date=${encodeURIComponent(date)}` : ""}`),
  getVisit: (visitId) => fetchJson(`/api/visits/${encodeURIComponent(visitId)}`),
  checkin: (payload, onSyncUpdate) => postJsonOrQueue("/api/visits/checkin", payload, `checkin:${payload.id}`, onSyncUpdate),
  completeVisit: (visitId, payload, onSyncUpdate) =>
    postJsonOrQueue(`/api/visits/${encodeURIComponent(visitId)}/complete`, payload, `complete:${visitId}`, onSyncUpdate),
  confirmOutlet: (visitId, confirmedOutletCode) =>
    postJsonOrQueue(`/api/visits/${encodeURIComponent(visitId)}/confirm-outlet`, { confirmed_outlet_code: confirmedOutletCode }, `confirm:${visitId}`),
  addFlagReason: (visitId, code, reason) =>
    postJsonOrQueue(`/api/visits/${encodeURIComponent(visitId)}/flags/${encodeURIComponent(code)}/reason`, { reason }, `reason:${visitId}:${code}`),
  getVisitTrust: (visitId) => fetchJson(`/api/visits/${encodeURIComponent(visitId)}/trust`),
  pendingCount: () => readQueue().length,
};
