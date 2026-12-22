import test from "node:test";
import assert from "node:assert/strict";
import {
  flights,
  airports,
  inv,
  snapshot,
  matches,
  riskLevel,
  utc,
} from "../lib/flights.ts";
test("18 vols distincts et répartition des risques", () => {
  assert.equal(new Set(flights.map((f) => f.no)).size, 18);
  assert.deepEqual(
    [1, 2, 3].map((n) => flights.filter((f) => f.status === n).length),
    [10, 5, 3],
  );
  assert.deepEqual([29, 30, 64, 65].map(riskLevel), [1, 2, 2, 3]);
});
test("Trajets, caps et boucles de simulation", () => {
  for (const f of flights) {
    for (const end of [0, 1]) {
      const [, lon, lat] = airports[end ? f.to : f.from];
      const [x, y] = f.position(end);
      assert.ok(Math.abs(x - lon) < 1e-8 && Math.abs(inv(y) - lat) < 1e-8);
    }
    for (let i = 0; i < 100; i++) {
      const s = snapshot(f, (f.duration * i) / 100);
      assert.ok(
        s.p >= 0 &&
          s.p < 1 &&
          s.angle >= 0 &&
          s.angle < 360 &&
          s.pos.every(Number.isFinite),
      );
    }
    assert.ok(Math.abs(snapshot(f, f.duration).p - f.start) < 1e-8);
  }
});
test("Recherche et horaires UTC", () => {
  for (const q of ["af 1504", "air france", "cdg", "rome"])
    assert.ok(matches(flights[0], q));
  assert.ok(flights.some((f) => matches(f, "COPENHAGUE")));
  assert.equal(utc(Date.parse("2026-01-01T23:59:00Z") + 120000), "00:01");
});
