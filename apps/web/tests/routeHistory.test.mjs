import test from "node:test";
import assert from "node:assert/strict";
import { otherAirport, readRoutes } from "../lib/routeHistory.ts";

const day = "2026-07-01";
const route = {
  target_date: day, direction: "arrival", departure_airport: "AMS",
  arrival_airport: "CDG", eligible_movements: 3,
};

test("aéroport distant selon le sens", () => {
  assert.equal(otherAirport(route), "AMS");
  assert.equal(otherAirport({ ...route, direction: "departure",
    departure_airport: "CDG", arrival_airport: "FIH" }), "FIH");
});

test("pagine sur la même journée et conserve les trajets hors carte", async () => {
  const signal = new AbortController().signal;
  const api = { async routes(query, received) {
    assert.equal(received, signal);
    assert.equal(query.date_from, day);
    assert.equal(query.date_to, day);
    assert.equal(query.direction, "arrival");
    return { total: 2, offset: query.offset, data: [query.offset === 0 ? route :
      { ...route, departure_airport: "FIH", eligible_movements: 5 }] };
  } };
  const rows = await readRoutes(api, day, "arrival", signal);
  assert.deepEqual(rows.map(otherAirport), ["FIH", "AMS"]);
});

test("aucun trajet, doublon ou date incohérente", async () => {
  const load = (data) => readRoutes({
    routes: async () => ({ data, total: data.length, offset: 0 }),
  }, day, "arrival", new AbortController().signal);
  assert.deepEqual(await load([]), []);
  await assert.rejects(load([route, route]), /incohérent/);
  await assert.rejects(load([{ ...route, target_date: "2026-07-02" }]), /incohérent/);
});

test("annulation avant requête", async () => {
  await assert.rejects(readRoutes({}, day, "arrival", AbortSignal.abort()), { name: "AbortError" });
});
