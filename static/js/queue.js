/** Offline-safe write queue backed by localStorage with idempotent replay. */

const QUEUE_KEY = "beatwise.queue";

export function readQueue(storage = globalThis.localStorage) {
  try {
    const raw = storage.getItem(QUEUE_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

export function writeQueue(items, storage = globalThis.localStorage) {
  storage.setItem(QUEUE_KEY, JSON.stringify(items));
}

export function enqueueItem(item, storage = globalThis.localStorage) {
  const q = readQueue(storage);
  if (!q.some((x) => x.id === item.id)) {
    q.push({ ...item, attempts: item.attempts || 0, queuedAt: item.queuedAt || Date.now() });
    writeQueue(q, storage);
  }
  return q.length;
}

export function computeBackoffMs(attempts) {
  return Math.min(30000, 1000 * Math.pow(2, Math.max(0, attempts)));
}

export async function flushQueue(senderFn, storage = globalThis.localStorage) {
  const q = readQueue(storage);
  if (q.length === 0) return { sent: 0, remaining: 0 };

  const remaining = [];
  let sent = 0;

  for (let i = 0; i < q.length; i++) {
    const item = q[i];
    try {
      const res = await senderFn(item);
      if (res && res.ok) {
        sent += 1;
      } else if (res && res.status >= 400 && res.status < 500 && res.status !== 408 && res.status !== 429) {
        // Permanent client error (e.g. 409/422): drop from queue rather than looping forever
        continue;
      } else {
        remaining.push({ ...item, attempts: (item.attempts || 0) + 1 });
        remaining.push(...q.slice(i + 1));
        break;
      }
    } catch {
      remaining.push({ ...item, attempts: (item.attempts || 0) + 1 });
      remaining.push(...q.slice(i + 1));
      break;
    }
  }

  writeQueue(remaining, storage);
  return { sent, remaining: remaining.length };
}

let flushTimer = null;

export function startQueueSync(onStatusChange) {
  const doFlush = async () => {
    const before = readQueue().length;
    if (before === 0) {
      onStatusChange?.({ online: navigator.onLine, pending: 0 });
      return;
    }
    const res = await flushQueue(async (item) => {
      const r = await fetch(item.url, {
        method: item.method || "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(item.body),
      });
      return { ok: r.ok, status: r.status };
    });
    onStatusChange?.({ online: navigator.onLine, pending: res.remaining });
    if (res.remaining > 0) {
      clearTimeout(flushTimer);
      flushTimer = setTimeout(doFlush, computeBackoffMs(1));
    }
  };

  window.addEventListener("online", doFlush);
  window.addEventListener("offline", () => onStatusChange?.({ online: false, pending: readQueue().length }));
  doFlush();
  return doFlush;
}
