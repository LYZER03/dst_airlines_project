import test from "node:test";
import assert from "node:assert/strict";
import { rate, delay, readDays } from "../lib/indicators.ts";

test("zéro, valeurs absentes, fractions et avances", () => {
  assert.equal(rate(null), "—");
  assert.equal(delay(null), "—");
  assert.equal(rate(0).replace(/\s/g, ""), "0%");
  assert.equal(rate(0.125).replace(/\s/g, ""), "12,5%");
  assert.equal(delay(-2.5), "-2,5 min");
  assert.equal(delay(0), "0 min");
});

test("730 résultats, filtres conservés sur les deux pages", async () => {
  const calls = [];
  const signal = new AbortController().signal;
  const period = { date_from: "2026-01-01", date_to: "2026-12-31" };
  const rows = await readDays({
    async daily({ offset, limit, ...filters }, received) {
      calls.push(offset);
      assert.equal(received, signal);
      assert.deepEqual(filters, period);
      assert.equal(limit, 500);
      return { total: 730, offset, data: Array(Math.min(limit, 730 - offset)).fill({}) };
    },
  }, period, signal);
  assert.deepEqual(calls, [0, 500]);
  assert.equal(rows.length, 730);
});

test("période vide ou pagination interrompue", async () => {
  const signal = new AbortController().signal;
  const api = (total) => ({ daily: async () => ({ offset: 0, data: [], total }) });
  assert.deepEqual(await readDays(api(0), {}, signal), []);
  await assert.rejects(readDays(api(12), {}, signal), /Pagination/);
});
