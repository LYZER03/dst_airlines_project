import test from "node:test";
import assert from "node:assert/strict";
import { hourly, metrics, reading } from "../lib/weather.ts";

const day = "2026-07-01";
const units = Object.fromEntries(metrics.map((key) => [key, "unit"]));
units.temperature_2m = "°C";
const report = (...data) => ({ day, airport: "CDG", timezone: "UTC", units, data });
function observation(missing = [], status = "complete") {
  return {
    scheduled_hour_utc: day + "T02:00:00+02:00",
    weather_status: status,
    weather_missing: missing,
    weather: Object.fromEntries(metrics.map((key) => [key, missing.includes(key) ? null : 0])),
  };
}

test("minuit UTC, zéro mesuré et code OMM zéro", () => {
  const row = observation();
  const slots = hourly(report(row), day);
  assert.equal(slots.length, 24);
  assert.equal(slots[0], row);
  assert.equal(reading("temperature_2m", row, units), "0 °C");
  assert.equal(reading("weather_code", row, units), "0");
});

test("distingue heure sans vol et observation manquante", () => {
  const slots = hourly(report(observation(metrics, "missing")), day);
  assert.equal(slots[0].weather_status, "missing");
  assert.equal(slots[1], null);
  assert.ok(hourly(report(), day).every((slot) => slot === null));
});

test("visibilité facultative et observation partielle", () => {
  const row = observation(["visibility"]);
  assert.equal(hourly(report(row), day)[0].weather_status, "complete");
  assert.equal(reading("visibility", row, units), "—");
  const partial = observation(["precipitation"], "partial");
  assert.equal(hourly(report(partial), day)[0].weather_status, "partial");
});

test("refuse les doublons, les heures hors journée et les statuts incohérents", () => {
  const row = observation();
  assert.throws(() => hourly(report(row, row), day));
  for (const scheduled_hour_utc of ["2026-07-02T00:00:00Z", day + "T01:30:00Z", day + "T00:00"]) {
    assert.throws(() => hourly(report({ ...row, scheduled_hour_utc }), day));
  }
  assert.throws(() => hourly(report(observation(["snowfall"])), day));
  assert.throws(() => hourly(report({ ...row, weather_missing: ["visibility"] }), day));
});
