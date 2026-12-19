import test from "node:test";
import assert from "node:assert/strict";

import {
  derivePriorityBadge,
  describeMomChange,
  formatDayShort,
  formatInrFull,
  formatInrShort,
  formatLocationVerdict,
  formatMonthShort,
  formatSamplePct,
  renderSparklineSvg,
} from "../format.js";
import { computeBackoffMs, enqueueItem, flushQueue, readQueue } from "../queue.js";

function makeMemoryStorage() {
  const map = new Map();
  return {
    getItem: (k) => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => map.set(k, String(v)),
    removeItem: (k) => map.delete(k),
  };
}

test("formatInrShort formats thousands, lakhs, and crores", () => {
  assert.equal(formatInrShort(500), "Rs 500");
  assert.equal(formatInrShort(68000), "Rs 68 K");
  assert.equal(formatInrShort(680000), "Rs 6.8 L");
  assert.equal(formatInrShort(12000000), "Rs 1.2 Cr");
  assert.equal(formatInrFull(1250000), "Rs 12,50,000");
});

test("formatMonthShort and formatDayShort format dates cleanly", () => {
  assert.equal(formatMonthShort("2026-07"), "Jul");
  assert.equal(formatDayShort("2026-07-12"), "12 Jul");
});

test("describeMomChange returns arrow and word for all cases", () => {
  assert.equal(describeMomChange(0, 0, null).word, "Flat");
  assert.equal(describeMomChange(100000, 0, null).word, "New");
  assert.equal(describeMomChange(0, 100000, -100).word, "Stopped");
  assert.equal(describeMomChange(150000, 100000, 50).word, "Up");
  assert.equal(describeMomChange(60000, 100000, -40).word, "Down");
});

test("derivePriorityBadge derives badge from billing_state and reasons", () => {
  assert.equal(derivePriorityBadge({ billing_state: "Lapsing", reasons: [] }).label, "Lapsing");
  assert.equal(
    derivePriorityBadge({ billing_state: "Active", reasons: ["Billing dropped -74% MoM"] }).label,
    "Declining"
  );
  assert.equal(derivePriorityBadge({ billing_state: "Never billed", reasons: [] }).label, "Reactivate");
  assert.equal(
    derivePriorityBadge({ billing_state: "Active", reasons: ["Growing +50% MoM"] }).label,
    "Growing"
  );
});

test("renderSparklineSvg generates valid inline SVG with month labels", () => {
  const svg = renderSparklineSvg([
    { month: "2026-02", value: 100 },
    { month: "2026-03", value: 200 },
  ]);
  assert.ok(svg.includes("<svg"));
  assert.ok(svg.includes("Feb"));
  assert.ok(svg.includes("Mar"));
});

test("queue deduplicates by id and flushes idempotently on recovery", async () => {
  const storage = makeMemoryStorage();
  enqueueItem({ id: "checkin:u1", url: "/api/visits/checkin", body: { id: "u1" } }, storage);
  enqueueItem({ id: "checkin:u1", url: "/api/visits/checkin", body: { id: "u1" } }, storage);
  assert.equal(readQueue(storage).length, 1);

  // First flush fails with network error -> stays queued with attempts=1
  const res1 = await flushQueue(async () => {
    throw new Error("offline");
  }, storage);
  assert.equal(res1.remaining, 1);
  assert.equal(readQueue(storage)[0].attempts, 1);

  // Second flush succeeds -> queue cleared
  const res2 = await flushQueue(async () => ({ ok: true, status: 200 }), storage);
  assert.equal(res2.sent, 1);
  assert.equal(res2.remaining, 0);
  assert.ok(computeBackoffMs(2) > computeBackoffMs(0));
});

test("formatLocationVerdict and formatSamplePct handle all trust states and small samples", () => {
  assert.equal(formatLocationVerdict("verified", 18).label, "Location verified");
  assert.equal(formatLocationVerdict("verified_ambiguous", 5).tone, "warn");
  assert.equal(formatLocationVerdict("unverified_no_gps_on_file", null).tone, "neutral");
  assert.equal(formatSamplePct(50.0, 12, 20), "Not enough data yet (n=12)");
  assert.equal(formatSamplePct(50.0, 25, 20), "50.0% (n=25)");
});
