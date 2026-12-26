import type { CSSProperties } from "react";
import { Locate, Plus, Minus, List } from "lucide-react";
import { colors, labels } from "../lib/flights";
import { useFlightMap, type MapProps } from "../hooks/useFlightMap";
export default function FlightMap(props: MapProps) {
  const { flights, selected, settings, select, listOpen, toggleList } = props;
  const { surface, base, route, markers, legend, error, actions } =
    useFlightMap(props);
  return (
    <>
      <div
        ref={surface}
        id="viewport"
        tabIndex={0}
        role="region"
        aria-label="Carte interactive des vols en Europe. Flèches pour se déplacer, plus et moins pour zoomer."
      >
        <canvas ref={base} />
        <canvas ref={route} />
        <div id="markers" className={settings.numbers ? "allnums" : ""}>
          {flights.map((f) => (
            <button
              key={f.no}
              ref={(el) => {
                if (el) markers.current.set(f.id, el);
                else markers.current.delete(f.id);
              }}
              className={"marker" + (f === selected ? " chosen" : "")}
              onClick={() => select(f)}
              style={{ "--status": colors[f.status] } as CSSProperties}
              aria-label={[
                f.no,
                f.airline,
                f.from + " vers " + f.to,
                labels[f.status],
              ].join(", ")}
            >
              <svg viewBox="0 0 32 32" aria-hidden="true">
                <use href="#jet" />
              </svg>
              <span className="tag">{f.no}</span>
            </button>
          ))}
        </div>
      </div>
      {error && (
        <div role="alert" className="error">
          Fond de carte indisponible.{" "}
          <button onClick={() => location.reload()}>Réessayer</button>
        </div>
      )}
      <div className="maptools">
        <button
          className="square"
          title="Recentrer sur l’Europe"
          aria-label="Recentrer sur l’Europe"
          onClick={() => actions.current.home()}
        >
          <Locate />
        </button>
        <div>
          <button
            id="plus"
            className="square"
            aria-label="Zoom avant"
            onClick={() => actions.current.zoom(1.35)}
          >
            <Plus />
          </button>
          <button
            className="square"
            aria-label="Zoom arrière"
            onClick={() => actions.current.zoom(1 / 1.35)}
          >
            <Minus />
          </button>
        </div>
      </div>
      <div className="mapbottom">
        <button id="list" aria-expanded={listOpen} onClick={toggleList}>
          <List />
          Liste des vols
        </button>
        {legend.km > 0 && (
          <div id="scale" style={{ width: legend.pixels }}>
            {legend.km} km
          </div>
        )}
      </div>
      <div className="credit">
        Natural Earth ·{" "}
        <a
          href="https://www.openstreetmap.org/copyright"
          target="_blank"
          rel="noopener"
        >
          © OpenStreetMap
        </a>
      </div>
    </>
  );
}
