import type { ModelInfo, Prediction, PredictionInput } from "./api";

export function schedule(value: string, horizon: number) {
  const planned = Date.parse(value + ":00Z");
  const decision = planned - horizon * 60000;
  if (!/^2026-\d\d-\d\dT\d\d:\d\d$/.test(value) || !Number.isFinite(planned) ||
      new Date(planned).toISOString().slice(0, 16) !== value) {
    throw new Error("Choisissez une date et une heure UTC valides en 2026.");
  }
  if (!Number.isSafeInteger(horizon) || horizon < 0 ||
      !Number.isFinite(new Date(decision).getTime())) throw new Error("Horizon invalide.");
  return {
    scheduled_utc: new Date(planned).toISOString(),
    decision_utc: new Date(decision).toISOString(),
  };
}

export function predictionInput(form: FormData, horizon: number): PredictionInput {
  const text = (name: string) => String(form.get(name) ?? "").trim();
  const direction = text("direction");
  const airport = text("airport").toUpperCase();
  if (direction !== "arrival" && direction !== "departure") throw new Error("Sens invalide.");
  if (!/^[A-Z]{3}$/.test(airport) || airport === "CDG") {
    throw new Error("Indiquez un code IATA de trois lettres différent de CDG.");
  }
  const known = text("history") === "known";
  if (!known && text("history") !== "none") throw new Error("Précisez le scénario historique.");
  const flights = known ? Number(text("flights")) : 0;
  const late = Number(text("late"));
  const mean = Number(text("mean"));
  if (known) {
    if (!Number.isSafeInteger(flights) || flights < 1 || !text("late") ||
        !Number.isSafeInteger(late) || late < 0 || late > flights) {
      throw new Error("Vérifiez les nombres de vols et de retards.");
    }
    if (!text("mean") || !Number.isFinite(mean) ||
        (late === 0 && mean > 15) || (late === flights && mean <= 15)) {
      throw new Error("Écart moyen incompatible avec le nombre de retards.");
    }
  }
  return {
    direction,
    departure_airport: direction === "arrival" ? airport : "CDG",
    arrival_airport: direction === "arrival" ? "CDG" : airport,
    ...schedule(text("planned"), horizon),
    prior_route_flights: flights,
    prior_route_avg_delay_minutes: known ? mean : null,
    prior_route_delay_rate: known ? late / flights : null,
  };
}

export function isHistoryMode(mode: unknown): mode is ModelInfo["history_mode"] {
  return mode === "strict" || mode === "simulated";
}

export function checkPrediction(value: Prediction, info: ModelInfo) {
  if (value?.model?.feature_version !== info.feature_version ||
      value.model.horizon_minutes !== info.horizon_minutes ||
      value.model.classifier !== info.classifier || value.model.regressor !== info.regressor ||
      !isHistoryMode(info.history_mode) || value.model.history_mode !== info.history_mode) {
    throw new Error("Modèles modifiés. Rouvrez l’onglet Prédiction.");
  }
  if (typeof value.is_delayed_prediction !== "boolean" ||
      !Number.isFinite(value.predicted_delay_minutes) ||
      !Number.isFinite(value.delay_probability) ||
      value.delay_probability < 0 || value.delay_probability > 1) {
    throw new Error("Résultat de prédiction invalide.");
  }
  return value;
}
