import test from "node:test";
import assert from "node:assert/strict";
import { filters, statusOf, utcStamp } from "../lib/history.ts";

test("conserve les zéros et normalise les codes IATA", () => {
  const form = new FormData();
  form.set("number", "007");
  form.set("arrival", "cdg");
  form.set("status", "onTime");
  const query = filters(form);
  assert.equal(query.flight_number, "007");
  assert.equal(query.arrival_airport, "CDG");
  assert.equal(query.is_delayed, false);
  assert.equal(query.departure_airport, undefined);
  form.set("status", "excluded");
  assert.equal(filters(form).is_eligible, false);
  assert.equal(filters(form).is_delayed, undefined);
});

test("une date unique est valide, une période inversée est refusée", () => {
  const form = new FormData();
  form.set("from", "2026-07-14");
  form.set("to", "2026-07-14");
  assert.equal(filters(form).date_from, filters(form).date_to);
  form.set("to", "2026-07-13");
  assert.throws(() => filters(form), /dépasse/);
});

test("conversion UTC et changement de date", () => {
  assert.equal(utcStamp("2026-07-01T00:15:00+02:00"), "30/06/2026 22:15");
  assert.equal(utcStamp(null), "—");
});

test("un vol exclu ne devient pas ponctuel", () => {
  assert.equal(statusOf({ exclusion_reason: "cancelled", is_delayed: null }), "Annulé");
  assert.equal(statusOf({ exclusion_reason: null, is_delayed: false }), "Écart ≤ 15 min");
  assert.equal(statusOf({ exclusion_reason: null, is_delayed: true }), "Retard > 15 min");
});
