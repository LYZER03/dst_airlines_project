"use client";

import { useEffect, useState, type FormEvent } from "react";
import { ChevronLeft, ChevronRight, RefreshCw } from "lucide-react";
import { ApiError, type ApiClient, type DailyStats, type Overview, type Period } from "../lib/api";
import { count, delay, rate, readDays } from "../lib/indicators";
import css from "./Dashboard.module.css";

const size = 12;
const first = "2026-01-01";
const last = "2026-12-31";

type Result = { summary: Overview; days: DailyStats[] };

export default function Dashboard({ api }: { api: ApiClient }) {
  const [period, setPeriod] = useState<Period>({ date_from: first, date_to: last });
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [invalid, setInvalid] = useState(false);
  const [offset, setOffset] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    Promise.all([api.overview(period, signal), readDays(api, period, signal)])
      .then(([summary, days]) => {
        if (!signal.aborted) setResult({ summary, days });
      })
      .catch((reason) => {
        if (signal.aborted) return;
        controller.abort();
        setError(reason instanceof ApiError ? reason.message : "Indicateurs indisponibles.");
      });
    return () => controller.abort();
  }, [api, period]);

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const date_from = String(values.get("start"));
    const date_to = String(values.get("end"));
    const direction = values.get("direction");
    setInvalid(date_from > date_to);
    if (date_from > date_to) return;
    setError("");
    setResult(null);
    setOffset(0);
    setPeriod({
      date_from, date_to,
      direction: direction === "arrival" || direction === "departure" ? direction : undefined,
    });
  }

  return (
    <div className={css.dashboard}>
      <form className={css.filters} onSubmit={apply} onChange={() => setInvalid(false)}>
        <label>Du
          <input type="date" name="start" min={first} max={last} defaultValue={first} required />
        </label>
        <label>Au
          <input type="date" name="end" min={first} max={last} defaultValue={last} required />
        </label>
        <label>Sens du vol
          <select name="direction">
            <option value="">Tous les mouvements</option>
            <option value="arrival">Arrivées</option>
            <option value="departure">Départs</option>
          </select>
        </label>
        <button type="submit"><RefreshCw aria-hidden="true" /> Appliquer</button>
      </form>
      {invalid && <div role="alert">La date de début doit précéder ou égaler la date de fin.</div>}
      <div className={css.scope}>
        {period.date_from?.split("-").reverse().join("/")} – {period.date_to?.split("-").reverse().join("/")}
        {" · "}{period.direction === "arrival" ? "Arrivées" :
          period.direction === "departure" ? "Départs" : "Arrivées et départs"}
        {" · Dates AF-KLM incluses"}
      </div>
      {error ? <div role="alert">{error} Relancez avec « Appliquer ».</div> :
        !result ? <div role="status">Chargement des indicateurs…</div> :
        !result.summary.total_movements ? <div role="status">Aucun mouvement sur cette période.</div> :
        <>
          <Summary data={result.summary} />
          <div className={css.note}>
            Retard strictement supérieur à 15 minutes. Taux et moyenne calculés sur les mouvements
            éligibles. Une moyenne négative indique une avance. Le tiret indique une valeur indisponible.
          </div>
          <div className={css.bar}>
            <h2>Résultats par jour</h2>
            {result.days.length > size && (
              <div className={css.pager}>
                <button aria-label="Page précédente" disabled={!offset}
                  onClick={() => setOffset(offset - size)}><ChevronLeft /></button>
                <span aria-live="polite">{offset + 1}–{Math.min(offset + size, result.days.length)}
                  {" sur "}{result.days.length}</span>
                <button aria-label="Page suivante" disabled={offset + size >= result.days.length}
                  onClick={() => setOffset(offset + size)}><ChevronRight /></button>
              </div>
            )}
          </div>
          {result.days.length ? (
            <div className={css.scroll} tabIndex={0} role="region" aria-label="Indicateurs journaliers">
              <table>
                <thead><tr>
                  {["Date", "Sens", "Mouvements", "Éligibles", "Annulés", "Retards", "Taux", "Écart moyen"]
                    .map((label) => <th key={label} scope="col">{label}</th>)}
                </tr></thead>
                <tbody>
                  {result.days.slice(offset, offset + size).map((day) => (
                    <tr key={day.target_date + day.direction}>
                      <th scope="row">{day.target_date.split("-").reverse().join("/")}</th>
                      <td>{day.direction === "arrival" ? "Arrivées" : "Départs"}</td>
                      <td>{count(day.total_movements)}</td>
                      <td>{count(day.eligible_movements)}</td>
                      <td>{count(day.cancelled_movements)}</td>
                      <td>{count(day.delayed_movements)}</td>
                      <td>
                        {day.delay_rate !== null && <meter aria-hidden="true" min={0} max={1} value={day.delay_rate} />}
                        {rate(day.delay_rate)}
                      </td>
                      <td>{delay(day.avg_delay_minutes)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <div role="status">Détail journalier indisponible.</div>}
        </>}
    </div>
  );
}

function Summary({ data }: { data: Overview }) {
  const items = [
    ["Mouvements", count(data.total_movements)],
    ["Éligibles", count(data.eligible_movements)],
    ["Annulés", count(data.cancelled_movements)],
    ["Retards", count(data.delayed_movements)],
    ["Taux de retard", rate(data.delay_rate)],
    ["Écart moyen", delay(data.avg_delay_minutes)],
  ];
  return (
    <dl className={css.tiles}>
      {items.map(([label, value]) => (
        <div key={label}><dt>{label}</dt><dd>{value}</dd></div>
      ))}
    </dl>
  );
}
