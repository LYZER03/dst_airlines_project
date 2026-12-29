import type { ApiClient, Movement } from "./api";

export type Search = NonNullable<Parameters<ApiClient["flights"]>[0]>;

export function filters(form: FormData): Search {
  const value = (key: string) => String(form.get(key) ?? "").trim().toUpperCase();
  const date_from = value("from") || undefined;
  const date_to = value("to") || undefined;
  if (date_from && date_to && date_from > date_to) {
    throw new Error("La date de début dépasse la date de fin.");
  }
  const direction = form.get("direction");
  const status = form.get("status");
  return {
    date_from, date_to,
    direction: direction === "arrival" || direction === "departure" ? direction : undefined,
    flight_number: value("number") || undefined,
    departure_airport: value("departure") || undefined,
    arrival_airport: value("arrival") || undefined,
    is_eligible: status === "excluded" ? false : status === "eligible" ? true : undefined,
    is_delayed: status === "late" ? true : status === "onTime" ? false : undefined,
  };
}

const reasons = new Map([
  ["cancelled", "Annulé"], ["diverted", "Dérouté"], ["surface", "Transport terrestre"],
  ["review_2c", "À vérifier (2C)"], ["missing_times", "Horaires incomplets"],
  ["missing_segment", "Segment absent"], ["ambiguous_segment", "Segment ambigu"],
]);

export function statusOf(row: Pick<Movement, "exclusion_reason" | "is_delayed">) {
  if (row.exclusion_reason) return reasons.get(row.exclusion_reason) ?? row.exclusion_reason;
  if (row.is_delayed === null) return "Indéterminé";
  return row.is_delayed ? "Retard > 15 min" : "Écart ≤ 15 min";
}

export function utcStamp(value: string | null) {
  if (!value) return "—";
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return "—";
  const iso = date.toISOString();
  return iso.slice(0, 10).split("-").reverse().join("/") + " " + iso.slice(11, 16);
}
