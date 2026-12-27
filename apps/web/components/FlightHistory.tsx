"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { ChevronLeft, ChevronRight, Search, X } from "lucide-react";
import { ApiError, type ApiClient, type Movement, type MovementDetail, type Page } from "../lib/api";
import { filters, statusOf, utcStamp, type Search as Criteria } from "../lib/history";
import { count, delay } from "../lib/indicators";
import ui from "./Dashboard.module.css";
import css from "./FlightHistory.module.css";

const size = 15;
const dateProps = { type: "date", min: "2026-01-01", max: "2026-12-31" };
const airportProps = { pattern: "[A-Za-z]{3}", maxLength: 3, title: "Code IATA de trois lettres" };

function label(row: Movement) {
  return [row.airline, row.flight_number].filter(Boolean).join(" ") || row.flight_id;
}

export default function FlightHistory({ api }: { api: ApiClient }) {
  const [query, setQuery] = useState<Criteria>({ offset: 0 });
  const [page, setPage] = useState<Page<Movement> | null>(null);
  const [error, setError] = useState("");
  const [selected, select] = useState<number | null>(null);
  const offset = query.offset ?? 0;

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    api.flights({ ...query, limit: size }, signal)
      .then((data) => { if (!signal.aborted) setPage(data); })
      .catch((e) => {
        if (!signal.aborted) setError(e instanceof ApiError ? e.message : "Recherche impossible.");
      });
    return () => controller.abort();
  }, [api, query]);

  function load(next: Criteria) {
    setError("");
    setPage(null);
    setQuery(next);
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      load({ ...filters(new FormData(event.currentTarget)), offset: 0 });
    } catch (e) {
      if (e instanceof Error) {
        const input = event.currentTarget.elements.namedItem("to") as HTMLInputElement;
        input.setCustomValidity(e.message);
        input.reportValidity();
      }
    }
  }

  return (
    <div className={ui.dashboard}>
      <form className={ui.filters} onSubmit={submit}
        onChange={(event) => {
          const end = event.currentTarget.elements.namedItem("to") as HTMLInputElement;
          end.setCustomValidity("");
        }}
        onReset={(event) => {
          (event.currentTarget.elements.namedItem("to") as HTMLInputElement).setCustomValidity("");
          load({ offset: 0 });
        }}>
        <label>Du<input {...dateProps} name="from" /></label>
        <label>Au<input {...dateProps} name="to" /></label>
        <label>Sens<select name="direction">
          <option value="">Tous</option><option value="arrival">Arrivées</option>
          <option value="departure">Départs</option>
        </select></label>
        <label>Numéro exact<input name="number" placeholder="756" maxLength={12}
          pattern="[A-Za-z0-9]{1,12}" /></label>
        <label>Départ<input {...airportProps} name="departure" placeholder="CDG" /></label>
        <label>Arrivée<input {...airportProps} name="arrival" placeholder="AMS" /></label>
        <label>Statut<select name="status">
          <option value="">Tous</option><option value="late">Retard &gt; 15 min</option>
          <option value="onTime">Écart ≤ 15 min</option>
          <option value="eligible">Éligibles</option><option value="excluded">Exclus</option>
        </select></label>
        <button type="submit"><Search aria-hidden="true" /> Rechercher</button>
        <button type="reset">Réinitialiser</button>
      </form>
      <p className={ui.note}>Dates AF-KLM incluses. Pour AF 756, saisissez 756.
        Le numéro seul peut correspondre à plusieurs compagnies.</p>
      {error ? <div role="alert">{error} Relancez la recherche.</div> :
        !page ? <div role="status">Recherche en cours…</div> :
        <>
          <div className={ui.bar}>
            <h2 role="status">{page.total ? "Mouvements trouvés · " + count(page.total) : "Aucun mouvement trouvé"}</h2>
            {(page.total > size || offset > 0) && (
              <div className={ui.pager}>
                <button aria-label="Page précédente" disabled={!offset}
                  onClick={() => load({ ...query, offset: Math.max(0, offset - size) })}><ChevronLeft /></button>
                <span>Page {1 + offset / size}</span>
                <button aria-label="Page suivante" disabled={offset + size >= page.total}
                  onClick={() => load({ ...query, offset: offset + size })}><ChevronRight /></button>
              </div>
            )}
          </div>
          {page.data.length > 0 && (
            <div className={ui.scroll} role="region" aria-label="Vols historiques" tabIndex={0}>
              <table>
                <thead><tr>{["Vol", "Trajet", "Sens", "Prévu à CDG (UTC)", "Écart", "Statut"].map(
                  (title) => <th key={title} scope="col">{title}</th>
                )}</tr></thead>
                <tbody>{page.data.map((row) => (
                  <tr key={row.movement_id}>
                    <th scope="row"><button className={css.open} aria-haspopup="dialog"
                      onClick={() => select(row.movement_id)}>{label(row)}</button></th>
                    <td>{row.departure_airport ?? "—"} → {row.arrival_airport ?? "—"}</td>
                    <td>{row.direction === "arrival" ? "Arrivée" : "Départ"}</td>
                    <td>{utcStamp(row.scheduled_utc)}</td>
                    <td>{delay(row.delay_minutes)}</td>
                    <td>{statusOf(row)}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </>}
      {selected !== null && <Details api={api} id={selected} close={() => select(null)} />}
    </div>
  );
}

function Details({ api, id, close }: { api: ApiClient; id: number; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [row, setRow] = useState<MovementDetail | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    const controller = new AbortController();
    const { signal } = controller;
    async function read() {
      try {
        const data = await api.flight(id, signal);
        if (!signal.aborted) setRow(data);
      } catch (e) {
        if (!signal.aborted) setError(e instanceof ApiError ? e.message : "Fiche indisponible.");
      }
    }
    void read();
    return () => { controller.abort(); node.close(); };
  }, [api, id]);

  return (
    <dialog ref={dialog} className={css.dialog} aria-labelledby="flight-title" onCancel={close}>
      <div className={ui.bar}>
        <h2 id="flight-title">{row ? label(row) : "Fiche du vol"}</h2>
        <button onClick={close} aria-label="Fermer la fiche"><X /></button>
      </div>
      {error ? <div role="alert">{error}</div> : !row ? <p role="status">Chargement…</p> :
        <>
          <strong>{row.departure_airport ?? "—"} → {row.arrival_airport ?? "—"}</strong>
          <p>{row.direction === "arrival" ? "Arrivée à CDG" : "Départ de CDG"} · {statusOf(row)}</p>
          <dl>
            {[
              ["Date AF-KLM", row.target_date],
              ["Appareil", row.aircraft_type],
              ["Horaire prévu (UTC)", utcStamp(row.scheduled_utc)],
              ["Horaire réel (UTC)", utcStamp(row.actual_utc)],
              ["Écart", delay(row.delay_minutes)],
              ["Heure sur piste (UTC)", utcStamp(row.runway_utc)],
              ["Import OpenSky", row.opensky_import_status],
              ["Rapprochement OpenSky", row.opensky_match_status],
              ["Indicatif", row.callsign],
              ["ICAO24", row.icao24],
            ].map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{value ?? "—"}</dd></div>)}
          </dl>
        </>}
    </dialog>
  );
}
