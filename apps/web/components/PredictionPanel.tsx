"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, type ApiClient, type ModelInfo, type Prediction } from "../lib/api";
import { utcStamp } from "../lib/history";
import { delay, rate } from "../lib/indicators";
import { checkPrediction, isHistoryMode, predictionInput, schedule } from "../lib/prediction";
import ui from "./Dashboard.module.css";
import css from "./PredictionPanel.module.css";

export default function PredictionPanel({ api }: { api: ApiClient }) {
  const [info, setInfo] = useState<ModelInfo | null>(null);
  const [error, setError] = useState("");
  const [attempt, retry] = useState(0);

  useEffect(() => {
    const ctrl = new AbortController();
    api.modelInfo(ctrl.signal).then((model) => {
      if (ctrl.signal.aborted) return;
      if (!isHistoryMode(model.history_mode) || !Number.isSafeInteger(model.horizon_minutes) ||
          model.horizon_minutes < 0 || typeof model.feature_version !== "string" ||
          !model.classifier || !model.regressor) throw new Error();
      setInfo(model);
    }).catch((e) => {
      if (!ctrl.signal.aborted) setError(e instanceof ApiError ? e.message : "Modèles incompatibles.");
    });
    return () => ctrl.abort();
  }, [api, attempt]);

  if (error) return <div className={ui.bar} role="alert">{error}
    <button className={css.retry} onClick={() => { setError(""); retry(attempt + 1); }}>
      Réessayer
    </button>
  </div>;
  if (!info) return <p role="status">Lecture des modèles actifs…</p>;
  return <Scenario api={api} info={info} />;
}

function Scenario({ api, info }: { api: ApiClient; info: ModelInfo }) {
  const [planned, setPlanned] = useState("");
  const [arrival, setArrival] = useState(true);
  const [known, setKnown] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<Prediction | null>(null);
  const [busy, setBusy] = useState(false);
  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => pending.current?.abort(), []);
  let decision = "—";
  if (planned) {
    try {
      decision = utcStamp(schedule(planned, info.horizon_minutes).decision_utc);
    } catch { decision = "Horaire invalide"; }
  }
  const mode = info.feature_version.replace(/^2026\.1-h\d+-/, "");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending.current) return;
    const ctrl = new AbortController();
    pending.current = ctrl;
    setError("");
    setResult(null);
    setBusy(true);
    try {
      const input = predictionInput(new FormData(event.currentTarget), info.horizon_minutes);
      const response = await api.predict(input, ctrl.signal);
      if (!ctrl.signal.aborted) setResult(checkPrediction(response, info));
    } catch (e) {
      if (!ctrl.signal.aborted) setError(e instanceof Error ? e.message : "Prédiction impossible.");
    } finally {
      pending.current = null;
      if (!ctrl.signal.aborted) setBusy(false);
    }
  }

  return (
    <section className={ui.dashboard} aria-label="Simulation de retard">
      <h2>Estimer un retard à CDG</h2>
      <p className={ui.note}>Simulation rétrospective sur vos hypothèses.
        Horizon du modèle : {info.horizon_minutes} min avant l’horaire prévu.</p>
      <div className={css.grid}>
        <form onSubmit={submit} onChange={() => { setResult(null); setError(""); }}>
          <fieldset disabled={busy} className={ui.filters}>
            <label>Sens du vol
              <select name="direction" onChange={(e) => setArrival(e.target.value === "arrival")}>
                <option value="arrival">Arrivée à CDG</option>
                <option value="departure">Départ de CDG</option>
              </select>
            </label>
            <label>{arrival ? "Provenance" : "Destination"} (IATA)
              <input name="airport" required maxLength={3} pattern="[A-Za-z]{3}" placeholder="AMS" />
            </label>
            <label>Horaire prévu à CDG (UTC)
              <input name="planned" type="datetime-local" required min="2026-01-01T00:00"
                max="2026-12-31T23:59" value={planned} onChange={(e) => setPlanned(e.target.value)} />
            </label>
            <div className={css.full}>Décision (UTC) · {decision}</div>
            <label className={css.full}>Historique du même trajet dans le même sens
              <select name="history" required defaultValue="" onChange={(e) => setKnown(e.target.value === "known")}>
                <option disabled value="">Choisir une hypothèse</option>
                <option value="none">Simuler un trajet sans vol antérieur</option>
                <option value="known">Saisir les statistiques antérieures</option>
              </select>
            </label>
            {known && <>
              <div className={css.full}>Utilisez uniquement les vols éligibles dont les heures prévue,
                réelle et de traitement Silver précèdent la décision.
                {mode !== "rolling" && " Respectez aussi la coupure du modèle au " + mode + "."}</div>
              <label>Vols antérieurs<input type="number" name="flights" min="1" required /></label>
              <label>Retards &gt; 15 min<input type="number" name="late" min="0" required /></label>
              <label>Écart moyen signé (min)<input type="number" step="any" name="mean" required /></label>
            </>}
            <button type="submit">{busy ? "Calcul en cours…" : "Estimer le retard"}</button>
          </fieldset>
          {error && <div role="alert">{error}</div>}
        </form>
        <div className={css.result} aria-live="polite">
          <h3>Résultat du scénario</h3>
          {result ? <>
            <p>Probabilité d’un retard supérieur à 15 minutes</p>
            <strong>{rate(result.delay_probability)}</strong>
            <meter min={0} max={1} value={result.delay_probability} aria-label="Probabilité de retard" />
            <p>Classe prédite · {result.is_delayed_prediction ? "Retard > 15 min" : "Écart ≤ 15 min"}</p>
            <p>Écart estimé · <b>{delay(result.predicted_delay_minutes)}</b></p>
            <small>Un écart négatif indique une avance. La classe et la durée sont estimées séparément.</small>
          </> : <p>{busy ? "Prédiction en cours…" : "Renseignez le trajet et lancez le calcul."}</p>}
          <footer>Classification · {info.classifier}<br />Régression · {info.regressor}
            <br />Version · {info.feature_version}</footer>
        </div>
      </div>
    </section>
  );
}
