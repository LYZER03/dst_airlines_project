"use client";

import { useEffect, useState } from "react";
import { ApiError, type ApiClient, type Direction, type RouteStats } from "../lib/api";
import { airports, merc } from "../lib/flights";
import { count, delay, rate, readDays } from "../lib/indicators";
import { otherAirport, readRoutes } from "../lib/routeHistory";
import ui from "./Dashboard.module.css";
import css from "./RouteMap.module.css";

type Base = { land: string; lakes: string; borders: string };
type Period = { day: string; direction: Direction };
const title = (row: RouteStats) => row.departure_airport + " → " + row.arrival_airport;
function point(code: string) {
  const [, lon, lat] = airports[code];
  return { x: lon * 1000, y: -merc(lat) * 1000 };
}
const hub = point("CDG");

export default function RouteMap({ api }: { api: ApiClient }) {
  const [days, setDays] = useState<Period[] | null>(null);
  const [day, setDay] = useState("");
  const [direction, setDirection] = useState<Direction>("arrival");
  const [error, setError] = useState(false);
  const [attempt, retry] = useState(0);

  useEffect(() => {
    const ctrl = new AbortController();
    readDays(api, {}, ctrl.signal).then((rows) => {
      if (ctrl.signal.aborted) return;
      const available = rows.filter((item) => item.eligible_movements > 0)
        .map((item) => ({ day: item.target_date, direction: item.direction }));
      setDays(available);
      if (available.length) {
        setDay(available[0].day);
        setDirection(available[0].direction);
      }
    }).catch(() => { if (!ctrl.signal.aborted) setError(true); });
    return () => ctrl.abort();
  }, [api, attempt]);

  if (error) return <p role="alert">Dates indisponibles. <button className={css.retry}
    onClick={() => { setError(false); retry(attempt + 1); }}>Réessayer</button></p>;
  if (!days) return <p role="status">Recherche des journées disponibles…</p>;
  if (!days.length) return <p role="status">Aucun mouvement éligible en 2026.</p>;
  return (
    <section className={ui.dashboard} aria-label="Carte des trajets historiques">
      <div className={ui.filters}>
        <label>Journée AF-KLM
          <select value={day} onChange={(e) => {
            const next = e.target.value;
            setDay(next);
            const options = days.filter((d) => d.day === next);
            if (!options.some((d) => d.direction === direction)) setDirection(options[0].direction);
          }}>
            {[...new Set(days.map((d) => d.day))].map((date) =>
              <option key={date} value={date}>{date.split("-").reverse().join("/")}</option>)}
          </select>
        </label>
        <label>Sens du vol
          <select value={direction} onChange={(e) =>
            setDirection(e.target.value === "arrival" ? "arrival" : "departure")}>
            {days.filter((d) => d.day === day).map((d) =>
              <option key={d.direction} value={d.direction}>
                {d.direction === "arrival" ? "Arrivées à CDG" : "Départs de CDG"}
              </option>)}
          </select>
        </label>
      </div>
      <p className={ui.note}>Liaisons schématiques entre aéroports. Seuls les mouvements
        éligibles avec trajet identifié sont comptés. Aucune position en direct.</p>
      <Routes key={day + direction} api={api} day={day} direction={direction} />
    </section>
  );
}

function Routes({ api, day, direction }: Period & { api: ApiClient }) {
  const [rows, setRows] = useState<RouteStats[] | null>(null);
  const [selection, select] = useState<RouteStats | null>(null);
  const [message, setMessage] = useState("");
  const [attempt, retry] = useState(0);

  useEffect(() => {
    const ctrl = new AbortController();
    readRoutes(api, day, direction, ctrl.signal).then((data) => {
      if (!ctrl.signal.aborted) setRows(data);
    }).catch((e) => {
      if (!ctrl.signal.aborted) setMessage(e instanceof ApiError ? e.message : "Trajets indisponibles.");
    });
    return () => ctrl.abort();
  }, [api, day, direction, attempt]);

  if (message) return <p role="alert">{message} <button className={css.retry}
    onClick={() => { setMessage(""); retry(attempt + 1); }}>Réessayer</button></p>;
  if (!rows) return <p role="status">Chargement des trajets…</p>;
  if (!rows.length) return <p role="status">Aucun trajet identifié pour cette sélection.</p>;
  const mapped = rows.filter((r) => otherAirport(r) !== "CDG" && Object.hasOwn(airports, otherAirport(r)));
  const active = selection ?? mapped[0] ?? rows[0];
  return (
    <div className={css.layout}>
      <div className={css.map}>
        {mapped.length ? <BaseMap rows={mapped} active={active} select={select} /> :
          <p>Aucun trajet couvert par le référentiel local.</p>}
        <p>{mapped.length} sur {rows.length} trajets cartographiables.
          Les aéroports sans coordonnées locales restent dans la liste.</p>
      </div>
      <div className={css.panel}>
        <div aria-live="polite">
          <h2>{title(active)}</h2>
          <p>{mapped.includes(active) ? airports[otherAirport(active)][0] : "Hors carte"}</p>
          <dl>
            <div><dt>Vols éligibles</dt><dd>{count(active.eligible_movements)}</dd></div>
            <div><dt>Retards &gt; 15 min</dt><dd>{count(active.delayed_movements)}</dd></div>
            <div><dt>Taux de retard</dt><dd>{rate(active.delay_rate)}</dd></div>
            <div><dt>Écart moyen</dt><dd>{delay(active.avg_delay_minutes)}</dd></div>
            <div><dt>Écart médian</dt><dd>{delay(active.median_delay_minutes)}</dd></div>
          </dl>
        </div>
        <h3>Trajets par volume</h3>
        <div className={css.list}>
          {rows.map((row) => <button key={otherAirport(row)}
            aria-pressed={row === active} onClick={() => select(row)}>
            <span>{title(row)}{mapped.includes(row) ? "" : " · hors carte"}</span>
            <b>{count(row.eligible_movements)}</b>
          </button>)}
        </div>
      </div>
    </div>
  );
}

function BaseMap({ rows, active, select }: {
  rows: RouteStats[]; active: RouteStats; select: (row: RouteStats) => void;
}) {
  const [base, setBase] = useState<Base | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const ctrl = new AbortController();
    fetch("/map.json", { signal: ctrl.signal }).then(async (res) => {
      if (!res.ok) throw new Error();
      const data: Base = await res.json();
      if (!ctrl.signal.aborted) setBase(data);
    }).catch(() => { if (!ctrl.signal.aborted) setFailed(true); });
    return () => ctrl.abort();
  }, []);
  if (failed) return <p role="alert">Fond de carte indisponible. Utilisez la liste des trajets.</p>;
  if (!base) return <p role="status">Chargement de la carte…</p>;
  const selected = rows.includes(active) ? point(otherAirport(active)) : null;
  return (
    <svg viewBox="-14500 -80000 44000 43000" role="group" aria-label="Liaisons européennes de CDG">
      <path d={base.land} fillRule="evenodd" fill="#20354b" stroke="#526982" strokeWidth="65" />
      <path d={base.lakes} fill="#091624" />
      <path d={base.borders} fill="none" stroke="#425c76" strokeWidth="65" />
      {rows.map((row) => {
        const { x, y } = point(otherAirport(row));
        return <line key={otherAirport(row)} x1={hub.x} y1={hub.y} x2={x} y2={y}
          stroke="#6eaffc" opacity=".5" strokeWidth="95" />;
      })}
      {selected && <line x1={hub.x} y1={hub.y} x2={selected.x} y2={selected.y}
        stroke="#54f6bd" strokeWidth="210" />}
      <circle cx={hub.x} cy={hub.y} r="420" fill="white" />
      <text x={hub.x} y={hub.y + 1700} textAnchor="middle">CDG</text>
      {rows.map((row) => {
        const code = otherAirport(row);
        const { x, y } = point(code);
        return <g key={code} role="button" tabIndex={0} aria-pressed={row === active}
          aria-label={title(row)} onClick={() => select(row)}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") { e.preventDefault(); select(row); }
          }}>
          <title>{title(row)} · {row.eligible_movements} vols</title>
          <circle cx={x} cy={y} r="620" fill="transparent" />
          <circle cx={x} cy={y} r={row === active ? 440 : 290}
            fill={row === active ? "#54f6bd" : "#8bc4ff"} stroke="#081523" strokeWidth="90" />
        </g>;
      })}
      {selected && <text x={selected.x} y={selected.y - 850} textAnchor="middle">
        {otherAirport(active)}
      </text>}
    </svg>
  );
}
