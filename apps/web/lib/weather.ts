import type { Observation, WeatherReport } from "./api";

type Metric = keyof Observation["weather"];
export const labels: Record<Metric, string> = {
  temperature_2m: "Température à 2 m",
  precipitation: "Précipitations",
  wind_speed_10m: "Vent à 10 m",
  wind_gusts_10m: "Rafales à 10 m",
  relative_humidity_2m: "Humidité relative à 2 m",
  visibility: "Visibilité",
  snowfall: "Neige",
  cloud_cover: "Couverture nuageuse",
  cloud_cover_low: "Nuages bas",
  weather_code: "Code météo OMM",
};
export const metrics = Object.keys(labels) as Metric[];
const format = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 3 });

export function reading(field: Metric, row: Observation, units: WeatherReport["units"]) {
  const value = row.weather[field];
  if (value === null) return "—";
  return format.format(value) + (field === "weather_code" ? "" : " " + units[field]);
}

export function hourly(report: WeatherReport, day: string) {
  if (report.airport !== "CDG" || report.timezone !== "UTC" || report.day !== day ||
      !Array.isArray(report.data) || !metrics.every((key) => report.units?.[key])) {
    throw new Error("Rapport météo incompatible");
  }
  const slots = Array<Observation | null>(24).fill(null);
  for (const row of report.data) {
    const stamp = row.scheduled_hour_utc;
    if (!stamp || !/(Z|[+-]\d\d:\d\d)$/.test(stamp)) throw new Error("Fuseau manquant");
    const time = new Date(stamp);
    const hour = time.getUTCHours();
    if (!Number.isFinite(time.getTime()) || time.toISOString().slice(0, 10) !== day ||
        time.getUTCMinutes() || time.getUTCSeconds() || time.getUTCMilliseconds() || slots[hour]) {
      throw new Error("Heure incohérente");
    }
    const missing = metrics.filter((key) => row.weather[key] === null);
    if (!metrics.every((key) => row.weather[key] === null || Number.isFinite(row.weather[key])) ||
        !Array.isArray(row.weather_missing) || row.weather_missing.length !== missing.length ||
        !missing.every((key) => row.weather_missing.includes(key))) {
      throw new Error("Mesures incohérentes");
    }
    const expected = missing.some((key) => key !== "visibility") ? "partial" : "complete";
    if (row.weather_status === "missing" ? missing.length !== metrics.length :
        row.weather_status !== expected) throw new Error("Statut météo incohérent");
    slots[hour] = row;
  }
  return slots;
}
