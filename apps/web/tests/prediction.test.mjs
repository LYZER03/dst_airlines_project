import test from "node:test";
import assert from "node:assert/strict";
import { schedule, predictionInput, checkPrediction } from "../lib/prediction.ts";

function form(values = {}) {
  const data = new FormData();
  const base = { direction: "arrival", airport: "ams", planned: "2026-07-01T00:15", history: "none" };
  for (const [k, v] of Object.entries({ ...base, ...values })) data.set(k, v);
  return data;
}

test("UTC indépendant du fuseau, changement d’année et horizon zéro", () => {
  assert.equal(schedule("2026-01-01T00:15", 60).decision_utc, "2025-12-31T23:15:00.000Z");
  const zero = schedule("2026-10-25T02:00", 0);
  assert.equal(zero.scheduled_utc, zero.decision_utc);
  assert.throws(() => schedule("2026-02-29T10:00", 15));
  assert.throws(() => schedule("2026-05-01T10:00", -1));
});

test("arrivée sans antécédent, aucune cible envoyée", () => {
  assert.deepEqual(predictionInput(form(), 60), {
    direction: "arrival", departure_airport: "AMS", arrival_airport: "CDG",
    scheduled_utc: "2026-07-01T00:15:00.000Z", decision_utc: "2026-06-30T23:15:00.000Z",
    prior_route_flights: 0, prior_route_avg_delay_minutes: null, prior_route_delay_rate: null,
  });
});

test("départ avec taux en fraction et moyenne signée", () => {
  const input = predictionInput(form({
    direction: "departure", history: "known", flights: 8, late: 1, mean: -2.5,
  }), 90);
  assert.equal(input.departure_airport, "CDG");
  assert.equal(input.arrival_airport, "AMS");
  assert.equal(input.prior_route_delay_rate, 0.125);
  assert.equal(input.prior_route_avg_delay_minutes, -2.5);
});

test("refuse les scénarios incomplets et les historiques incohérents", () => {
  for (const values of [
    { airport: "CDG" }, { history: "" }, { history: "known" },
    { history: "known", flights: 1, late: 2, mean: 22 },
    { history: "known", flights: 2, late: 2, mean: 15 },
  ]) assert.throws(() => predictionInput(form(values), 60));
});

test("classe et durée distinctes, version ou probabilité invalide", () => {
  const model = { history_mode: "strict", feature_version: "2026.1-h60-rolling",
    horizon_minutes: 60, classifier: "logistic", regressor: "ridge" };
  const response = { model, is_delayed_prediction: true, delay_probability: 0.7,
    predicted_delay_minutes: 11 };
  assert.equal(checkPrediction(response, model), response);
  assert.throws(() => checkPrediction(response, { ...model, horizon_minutes: 90 }));
  assert.throws(() => checkPrediction({ ...response, delay_probability: 2 }, model));
});
