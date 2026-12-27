import {
  Compass,
  Gauge,
  Info,
  Locate,
  LocateFixed,
  MoveVertical,
  PlaneLanding,
  X,
} from "lucide-react";
import type { CSSProperties, RefObject } from "react";
import {
  airports,
  colors,
  labels,
  snapshot,
  utc,
  type Flight,
  type Preferences,
} from "../lib/flights";

type Props = {
  panel: RefObject<HTMLElement | null>;
  flight: Flight | null;
  settings: Preferences;
  now: number;
  elapsed: number;
  close: () => void;
  following: boolean;
  toggleFollow: () => void;
  showInfo: boolean;
  toggleInfo: () => void;
};
const fmt = (n: number) => Math.round(n).toLocaleString("fr-FR");
export default function FlightPanel({
  panel,
  flight,
  settings,
  now,
  elapsed,
  close,
  following,
  toggleFollow,
  showInfo,
  toggleInfo,
}: Props) {
  if (!flight) return <aside id="panel" ref={panel} hidden />;
  const f = snapshot(flight, elapsed);
  const metrics = [
    [
      MoveVertical,
      "Altitude",
      fmt(f.altitude * (settings.altunit === "m" ? 0.3048 : 1)),
      settings.altunit,
    ],
    [
      Gauge,
      "Vitesse",
      fmt(f.speed / (settings.spdunit === "kt" ? 1.852 : 1)),
      settings.spdunit,
    ],
    [
      PlaneLanding,
      "Arrivée estimée",
      now ? utc(now + 1000 * f.duration * (1 - f.p)) : "--:--",
      "UTC",
    ],
    [
      Compass,
      "Cap",
      (Math.round(f.angle) % 360) + "°",
      ["N", "NE", "E", "SE", "S", "SO", "O", "NO"][
        Math.round(f.angle / 45) % 8
      ],
    ],
  ] as const;
  return (
    <aside
      key={f.no}
      id="panel"
      aria-label="Détails du vol"
      ref={panel}
      style={{ "--status": colors[f.status] } as CSSProperties}
    >
      <div className="photo">
        <button
          id="close"
          className="square"
          title="Fermer la fiche"
          aria-label="Fermer la fiche du vol"
          onClick={close}
        >
          <X />
        </button>
      </div>
      <div className="details">
        <div className="identity">
          <div id="logo" style={{ color: f.color }} aria-hidden="true">
            {f.no.startsWith("AF") ? (
              <svg width="31" viewBox="0 0 40 40">
                <path fill="#ed1639" d="M22 4h12L18 31q-3 5-9 5H3q4-1 6-6Z" />
              </svg>
            ) : (
              f.no.slice(0, 2)
            )}
          </div>
          <div>
            <h1>{f.no}</h1>
            <div id="airline">{f.airline}</div>
          </div>
          <div id="badge">
            <span className="dot" />
            {labels[f.status]}
          </div>
        </div>
        <div className="route">
          <div>
            <b>{f.from}</b>
            <span>{airports[f.from][0]}</span>
          </div>
          <div className="progress">
            <div id="journey" style={{ width: 100 * f.p + "%" }}>
              <svg viewBox="0 0 32 32" aria-hidden="true">
                <use href="#jet" />
              </svg>
            </div>
          </div>
          <div>
            <b>{f.to}</b>
            <span>{airports[f.to][0]}</span>
          </div>
        </div>
        <div className="metrics">
          {metrics.map(([Icon, name, value, unit]) => (
            <div key={name}>
              <span>
                <Icon />
                {name}
              </span>
              <strong>
                {value} <em>{unit}</em>
              </strong>
            </div>
          ))}
        </div>
        <div className="risk">
          <div>
            Probabilité de retard
            <button
              id="info"
              aria-label="À propos de la probabilité de retard"
              aria-expanded={showInfo}
              onClick={toggleInfo}
            >
              <Info />
            </button>
            <b id="prob">{f.risk} %</b>
          </div>
          <div
            id="gauge"
            role="meter"
            aria-label="Probabilité simulée de retard"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={f.risk}
          >
            <div id="thumb" style={{ left: f.risk + "%" }} />
          </div>
          <div id="legend">
            <span>0 %</span>
            <span>50 %</span>
            <span>100 %</span>
          </div>
          {showInfo && (
            <div id="tip" className="popover">
              Estimation simulée du risque d’arriver avec plus de 15 minutes de
              retard. Vert en dessous de 30 %, orange de 30 à moins de 65 %, rouge à
              partir de 65 %.
            </div>
          )}
        </div>
        <button id="follow" aria-pressed={following} onClick={toggleFollow}>
          {following ? (
            <>
              <LocateFixed />
              Arrêter le suivi
            </>
          ) : (
            <>
              <Locate />
              Suivre le vol
            </>
          )}
        </button>
      </div>
    </aside>
  );
}
