"use client";
import { useEffect, useRef, useState } from "react";
import type { CSSProperties } from "react";
import {
  Map as GLMap,
  AttributionControl,
  type GeoJSONSource,
} from "maplibre-gl";
import {
  List,
  Locate,
  Plus,
  Minus,
  CloudSun,
  Wind,
  CloudRain,
  Cloud,
  Plane,
  Building2,
  Mountain,
  Compass,
  X,
} from "lucide-react";
import type { MapProps } from "../../hooks/useFlightMap";
import { colors, labels, inv, snapshot, type Flight } from "../../lib/flights";
import { overview } from "./overview";
import { flightStyle } from "./style";
import { aircraftLayer } from "./aircraft";
import { clearSky, weatherPainter, type Weather } from "./weather";
import "maplibre-gl/dist/maplibre-gl.css";
import "./scene.css";

type Props = MapProps & { fallback: () => void };
const layers = [
  ["clouds", "Nuages", Cloud],
  ["wind", "Vent", Wind],
  ["rain", "Précipitations", CloudRain],
] as const;
function location(f: Flight, t: number): [number, number] {
  const [x, y] = f.position(t);
  return [x, inv(y)];
}
function at(f: Flight, t: number) {
  const a = snapshot(f, t);
  return { center: location(f, a.p), elevation: a.altitude * 0.3048 };
}
export default function Scene(props: Props) {
  const { flights, selected, settings, select, toggleList, listOpen } = props;
  const container = useRef<HTMLDivElement>(null),
    weatherCanvas = useRef<HTMLCanvasElement>(null);
  const markers = useRef(new Map<number, HTMLButtonElement>());
  const current = useRef(props);
  const [weather, setWeather] = useState<Weather>(clearSky),
    [open, show] = useState(false);
  const [warning, warn] = useState("");
  const layersRef = useRef(weather);
  const actions = useRef({
    home: () => {},
    zoom: (_n: number) => {},
    focus: () => {},
    cdg: () => {},
    alps: () => {},
    north: () => {},
  });
  useEffect(() => {
    current.current = props;
    layersRef.current = weather;
  });
  useEffect(() => {
    const root = container.current!,
      overlay = weatherCanvas.current!;
    let map: GLMap;
    const fallback = () => current.current.fallback();
    try {
      map = new GLMap({
        container: root,
        style: flightStyle(),
        center: [8, 48],
        zoom: 4,
        pitch: 24,
        maxPitch: 72,
        minZoom: 2,
        maxZoom: 18,
        attributionControl: false,
        renderWorldCopies: false,
        canvasContextAttributes: { antialias: true },
      });
    } catch {
      fallback();
      return;
    }
    map.addControl(new AttributionControl({ compact: true }), "bottom-right");
    let alive = true,
      ready = false,
      frame = 0,
      lastPaint = -1,
      lastTime = -1,
      lastRoute = -1,
      previous: Flight | null = null,
      tracking = false;
    let preferences = "",
      weatherState: Weather | undefined;
    const controller = new AbortController();
    const reduced = window.matchMedia(
      "(prefers-reduced-motion: reduce)",
    ).matches;
    const duration = reduced ? 0 : 850;
    const paint = weatherPainter(overlay, map);
    function dismiss(e: PointerEvent | KeyboardEvent) {
      if (
        e instanceof KeyboardEvent
          ? e.key === "Escape"
          : !(e.target as Element).closest(".glMenu")
      )
        show(false);
    }
    document.addEventListener("pointerdown", dismiss);
    document.addEventListener("keydown", dismiss);
    function padding() {
      const panel = current.current.panel.current;
      const hasPanel = panel && !panel.hidden;
      const mobile = root.clientWidth <= 760;
      return {
        top: mobile ? 92 : 72,
        bottom:
          hasPanel && mobile
            ? Math.min(panel.offsetHeight, root.clientHeight * 0.54)
            : 48,
        left: 32,
        right: hasPanel && !mobile ? panel.offsetWidth + 36 : 32,
      };
    }
    function release() {
      current.current.stopFollowing();
      tracking = false;
      map.setCenterClampedToGround(true);
      if (map.getCenterElevation() > 0)
        map.setCenterElevation(
          map.getTerrain()
            ? map.queryTerrainElevation(map.getCenter()) || 0
            : 0,
        );
    }
    function home(ms = duration) {
      release();
      const pad = padding();
      const width = root.clientWidth - pad.left - pad.right;
      const height = root.clientHeight - pad.top - pad.bottom;
      const zoom = Math.max(
        2,
        Math.min(
          5,
          Math.log2(
            (Math.max(1, Math.min(width / 39, height / 43)) * 360) / 512,
          ),
        ),
      );
      map.easeTo({
        center: [7.25, 48.15],
        zoom,
        padding: pad,
        pitch: 18,
        bearing: 0,
        duration: ms,
      });
    }
    function focus() {
      const p = current.current,
        f = p.selected;
      if (!f) return;
      const a = snapshot(f, p.time.current);
      map.setCenterClampedToGround(false);
      map.easeTo({
        ...at(f, p.time.current),
        zoom: 10.4,
        pitch: 57,
        bearing: a.angle - 28,
        padding: padding(),
        duration,
      });
    }
    function landmark(center: [number, number], zoom: number, bearing: number) {
      release();
      map.flyTo({
        center,
        zoom,
        bearing,
        pitch: 64,
        padding: padding(),
        duration: reduced ? 0 : 1500,
      });
    }
    actions.current = {
      home: () => home(),
      focus,
      cdg: () => landmark([2.549, 49.004], 15.6, 25),
      alps: () => landmark([6.865, 45.837], 11.5, -20),
      north: () => map.resetNorth({ duration }),
      zoom: (n) => {
        const p = current.current;
        if (n > 0 && p.selected && map.getZoom() < 7) {
          focus();
          return;
        }
        map.zoomTo(map.getZoom() + n, { duration: duration / 3 });
      },
    };
    map.on("dragstart", release);
    map.on("webglcontextlost", fallback);
    map.on("zoomend", () => {
      if (!alive) return;
      const z = map.getZoom();
      if (z < 6.5 && map.getPitch() > 32)
        map.easeTo({ pitch: 22, duration: duration / 2 });
      if (z >= 7 && map.getPitch() < 35)
        map.easeTo({ pitch: 54, duration: duration / 2 });
    });
    map.on("error", (event) => {
      if (!alive) return;
      const id = "sourceId" in event ? event.sourceId : "";
      if (id === "world" || id === "relief" || id === "shade")
        warn("Certaines tuiles sont indisponibles.");
    });
    map.on("style.load", () => {
      if (!alive) return;
      overview(map, controller.signal)
        .then(() => {
          preferences = "";
        })
        .catch(() => {});
      map.addLayer(aircraftLayer(map, () => current.current, markers.current));
      ready = true;
    });
    function syncRoute(f: Flight | null, time: number) {
      const p = f ? snapshot(f, time).p : 0;
      const source = map.getSource<GeoJSONSource>("legs");
      if (!source) return;
      source.setData({
        type: "FeatureCollection",
        features: f
          ? [
              [0, p],
              [p, 1],
            ].map(([start, end], i) => ({
              type: "Feature" as const,
              properties: { part: i ? "next" : "past" },
              geometry: {
                type: "LineString" as const,
                coordinates: Array.from({ length: 81 }, (_, k) =>
                  location(f, start + ((end - start) * k) / 80),
                ),
              },
            }))
          : [],
      });
    }
    function tick(now: number) {
      if (!alive) return;
      frame = requestAnimationFrame(tick);
      if (!ready || document.hidden || now - lastPaint < 32) return;
      lastPaint = now;
      const p = current.current,
        f = p.selected,
        time = p.time.current;
      const changed = previous !== f;
      const terrain = p.settings.terrain && map.getZoom() >= 6.5;
      const prefs = [terrain, p.settings.terrain, p.settings.places].join();
      if (preferences !== prefs) {
        map.setLayoutProperty(
          "places",
          "visibility",
          p.settings.places ? "visible" : "none",
        );
        if (map.getLayer("overview"))
          map.setLayoutProperty(
            "overview",
            "visibility",
            p.settings.terrain ? "visible" : "none",
          );
        map.setLayoutProperty(
          "shade",
          "visibility",
          terrain ? "visible" : "none",
        );
        if (!!map.getTerrain() !== terrain)
          map.setTerrain(
            terrain ? { source: "relief", exaggeration: 1.28 } : null,
          );
        preferences = prefs;
      }
      if (changed || lastTime < 0) {
        if (tracking || !map.getCenterClampedToGround()) release();
        if (f && lastTime >= 0)
          map.easeTo({
            center: at(f, time).center,
            zoom: Math.min(6, map.getZoom()),
            pitch: 26,
            padding: padding(),
            duration,
          });
        else home(0);
      }
      if (p.following && f) {
        if (!tracking) {
          tracking = true;
          focus();
        } else if (!map.isMoving() && time !== lastTime)
          map.jumpTo(at(f, time));
      } else if (tracking) {
        release();
      }
      if (changed || Math.abs(lastRoute - time) > 3 || lastRoute < 0) {
        syncRoute(f, time);
        lastRoute = time;
      }
      if (time !== lastTime || changed || weatherState !== layersRef.current)
        map.triggerRepaint();
      paint(layersRef.current, time);
      previous = f;
      lastTime = time;
      weatherState = layersRef.current;
    }
    const resize = new ResizeObserver(() => {
      map.resize();
      if (!map.isMoving()) map.setPadding(padding());
    });
    resize.observe(root);
    home(0);
    tick(0);
    return () => {
      alive = false;
      document.removeEventListener("pointerdown", dismiss);
      document.removeEventListener("keydown", dismiss);
      controller.abort();
      cancelAnimationFrame(frame);
      resize.disconnect();
      map.remove();
    };
  }, []);
  const enabled = layers.filter(([k]) => weather[k]);
  return (
    <>
      <div
        className="glSurface"
        id="viewport"
        role="region"
        aria-label="Carte 3D des vols simulés"
      >
        <div ref={container} className="glHost" />
        <canvas ref={weatherCanvas} className="wxOverlay" aria-hidden="true" />
        <div id="markers" className={settings.numbers ? "allnums" : ""}>
          {flights.map((f) => (
            <button
              type="button"
              ref={(el) => {
                if (el) markers.current.set(f.id, el);
                else markers.current.delete(f.id);
              }}
              className={"marker" + (selected === f ? " chosen" : "")}
              key={f.id}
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
      <div className="maptools glTools">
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
            onClick={() => actions.current.zoom(1)}
          >
            <Plus />
          </button>
          <button
            className="square"
            aria-label="Zoom arrière"
            onClick={() => actions.current.zoom(-1)}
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
      </div>
      <div className="glMenu">
        <button
          className="glTrigger"
          aria-expanded={open}
          title="Carte 3D et météo simulée"
          onClick={() => show(!open)}
        >
          <CloudSun size={18} />
          {enabled.length ? "Météo simulée · " + enabled.length : "Carte 3D"}
        </button>
        {open && (
          <section
            className="glOptions popover"
            aria-label="Options 3D"
            onKeyDown={(e) => {
              if (e.key === "Escape") show(false);
            }}
          >
            <h2>
              Météo simulée
              <button
                aria-label="Fermer les options"
                onClick={() => show(false)}
              >
                <X size={18} />
              </button>
            </h2>
            {layers.map(([k, label, Icon]) => (
              <button
                key={k}
                aria-pressed={weather[k]}
                onClick={() => setWeather((w) => ({ ...w, [k]: !w[k] }))}
              >
                <Icon size={17} />
                {label}
                <span />
              </button>
            ))}
            <small>Horloge des vols · Données fictives</small>
            <hr />
            {selected && (
              <button
                onClick={() => {
                  actions.current.focus();
                  show(false);
                }}
              >
                <Plane size={17} />
                Voir {selected.no} en 3D
              </button>
            )}
            <button
              onClick={() => {
                actions.current.cdg();
                show(false);
              }}
            >
              <Building2 size={17} />
              Bâtiments de CDG
            </button>
            <button
              onClick={() => {
                actions.current.alps();
                show(false);
              }}
            >
              <Mountain size={17} />
              Massif du Mont-Blanc
            </button>
            <button
              onClick={() => {
                actions.current.north();
                show(false);
              }}
            >
              <Compass size={17} />
              Nord en haut
            </button>
            <button onClick={props.fallback}>Passer en 2D</button>
          </section>
        )}
      </div>
      {warning && (
        <button className="glWarning" onClick={props.fallback}>
          {warning} Vue 2D
        </button>
      )}
    </>
  );
}
