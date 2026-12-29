"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, type ApiClient, type WeatherReport } from "../lib/api";
import { hourly, labels, metrics, reading } from "../lib/weather";
import ui from "./Dashboard.module.css";
import css from "./WeatherPanel.module.css";

const states = {
  complete: "Complète",
  partial: "Partielle",
  missing: "Manquante",
  no_schedule: "Sans horaire",
};
type Day = { report: WeatherReport; slots: ReturnType<typeof hourly> };
const clock = (hour: number) => String(hour).padStart(2, "0") + " h";

export default function WeatherPanel({ api }: { api: ApiClient }) {
  const [data, setData] = useState<Day | null>(null);
  const [hour, setHour] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => pending.current?.abort(), []);

  function clear() {
    pending.current?.abort();
    pending.current = null;
    setBusy(false);
    setError("");
    setData(null);
  }

  async function load(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const day = String(new FormData(event.currentTarget).get("day"));
    clear();
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    try {
      const report = await api.weather(day, undefined, controller.signal);
      if (controller.signal.aborted) return;
      const slots = hourly(report, day);
      const measured = slots.findIndex((slot) => slot && slot.weather_status !== "missing");
      setHour(measured >= 0 ? measured : Math.max(0, slots.findIndex(Boolean)));
      setData({ report, slots });
    } catch (e) {
      if (!controller.signal.aborted) {
        setError(e instanceof ApiError ? e.message : "Rapport météo incohérent ou illisible.");
      }
    } finally {
      if (pending.current === controller) {
        pending.current = null;
        setBusy(false);
      }
    }
  }

  const current = data?.slots[hour];
  return (
    <section className={ui.dashboard} aria-label="Météo historique de Paris-CDG">
      <h2>Météo à Paris-CDG</h2>
      <p className={ui.note}>Choisissez une journée de 2026. Les observations sont associées à
        l’heure prévue des mouvements enregistrés dans Gold. Toutes les heures sont en UTC.</p>
      <form className={ui.filters} onSubmit={load}>
        <label>Journée UTC
          <input type="date" name="day" min="2026-01-01" max="2026-12-31" required onChange={clear} />
        </label>
        <button type="submit" disabled={busy}>Afficher la météo</button>
      </form>
      {busy && <p role="status">Chargement des observations…</p>}
      {error && <p role="alert">{error} Relancez la recherche.</p>}
      {data && (data.report.data.length === 0 ?
        <p role="status">Aucun mouvement enregistré dans Gold pour cette journée UTC.</p> :
        <>
          <div className={ui.bar}>
            <h2>{data.report.day.split("-").reverse().join("/")}</h2>
            <span>{data.report.data.length} créneaux avec mouvement sur 24</span>
          </div>
          <div className={css.hours} role="group" aria-label="Choisir une heure UTC">
            {data.slots.map((slot, index) => (
              <button key={index} type="button" aria-pressed={index === hour}
                data-state={slot?.weather_status ?? "empty"} onClick={() => setHour(index)}>
                <b>{clock(index)}</b>
                <span>{slot ? states[slot.weather_status] : "Sans vol"}</span>
              </button>
            ))}
          </div>
          <div aria-live="polite" className={css.detail}>
            <h3>{clock(hour)} UTC</h3>
            {!current ? <p>Aucun mouvement enregistré à cette heure dans Gold.</p> :
              current.weather_status === "missing" ?
                <p>Mouvement présent, sans observation météo associée.</p> :
                <>
                  <dl className={css.metrics}>
                    {metrics.map((key) => (
                      <div key={key}>
                        <dt>{labels[key]}</dt>
                        <dd>{reading(key, current, data.report.units)}</dd>
                      </div>
                    ))}
                  </dl>
                  {current.weather_missing.length > 0 &&
                    <p className={ui.note}>Mesures absentes · {metrics.filter((key) =>
                      current.weather[key] === null).map((key) => labels[key]).join(", ")}.
                      {current.weather.visibility === null && " La visibilité est facultative."}</p>}
                </>}
          </div>
        </>)}
    </section>
  );
}
