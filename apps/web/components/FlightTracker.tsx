"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, Clock3, Settings, X } from "lucide-react";
import { defaults, flights, utc, type Flight } from "../lib/flights";
import dynamic from "next/dynamic";
import FlatMap from "./FlightMap";
import type { MapProps } from "../hooks/useFlightMap";
import FlightPanel from "./FlightPanel";

import { useSimulation } from "../hooks/useSimulation";
import { FlightSearch, FlightRow } from "./FlightSearch";
import { FlightFilters } from "./FlightFilters";
import { MapPreferences } from "./MapPreferences";
import { SimulationControls } from "./SimulationControls";

type Menu = "results" | "prefs" | "simulation" | "flightlist" | "tip" | null;

const Scene = dynamic(() => import("./map3d/Scene"), {
  ssr: false,
  loading: () => (
    <div role="status" className="mapbottom">
      Chargement de la carte 3D…
    </div>
  ),
});
function FlightMap(props: MapProps) {
  const [flat, setFlat] = useState(false);
  if (flat)
    return (
      <>
        <FlatMap {...props} />
        <button className="retryScene" onClick={() => setFlat(false)}>
          Réessayer la 3D
        </button>
      </>
    );
  return <Scene {...props} fallback={() => setFlat(true)} />;
}

export default function FlightTracker() {
  const [selected, setSelected] = useState<Flight | null>(null);
  const [filter, setFilter] = useState(0),
    [following, setFollowing] = useState(false);
  const [settings, configure] = useState(defaults);
  const [query, setQuery] = useState(""),
    [cursor, setCursor] = useState(-1);
  const [menu, setMenu] = useState<Menu>(null);
  const [paused, setPaused] = useState(false),
    [rate, setRate] = useState(5);
  const { time, now, elapsed } = useSimulation(rate, paused);
  const search = useRef<HTMLInputElement>(null),
    panel = useRef<HTMLElement>(null);
  const visible = useMemo(
    () => flights.filter((f) => !filter || f.status === filter),
    [filter],
  );
  const toggle = (id: Menu) => setMenu((prev) => (prev === id ? null : id));
  function choose(f: Flight | null) {
    setFollowing(false);
    setSelected(f);
    setMenu(null);
    setQuery("");
    setCursor(-1);
    if (f && filter && filter !== f.status) setFilter(0);
    search.current?.blur();
  }
  useEffect(() => {
    if (window.innerWidth > 760) setSelected(flights[0]);
  }, []);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (menu) {
          setMenu(null);
          search.current?.blur();
        } else {
          setFollowing(false);
          setSelected(null);
        }
      }
      if (e.key === "/" && e.target !== search.current) {
        e.preventDefault();
        search.current?.focus();
      }
    };
    const outside = (e: PointerEvent) => {
      if (
        !(e.target as Element).closest(
          ".popover,.searchbox,#sim,#settings,#list,#info",
        )
      )
        setMenu(null);
    };
    document.addEventListener("keydown", key);
    document.addEventListener("pointerdown", outside);
    return () => {
      document.removeEventListener("keydown", key);
      document.removeEventListener("pointerdown", outside);
    };
  }, [menu]);
  return (
    <>
      <header>
        <div className="brand">
          <img src="/brand.svg" alt="" width="44" height="44" />
          <b>DST</b> Airlines
        </div>
        <FlightSearch
          search={search}
          open={menu === "results"}
          showResults={() => setMenu("results")}
          choose={choose}
          query={query}
          cursor={cursor}
          setQuery={setQuery}
          setCursor={setCursor}
        />
        <div className="tools">
          <button
            id="sim"
            className={"simulation" + (paused ? " paused" : "")}
            aria-label="Contrôler la simulation"
            aria-expanded={menu === "simulation"}
            onClick={() => toggle("simulation")}
          >
            <span className="pulse" />
            <span>{paused ? "En pause" : "Simulation"}</span>
            <ChevronDown />
          </button>
          <span className="clock">
            <Clock3 />
            <time>{now ? utc(now, true) : "--:--:--"}</time>
            <span>UTC</span>
          </span>
          <button
            className="settings square"
            id="settings"
            title="Paramètres"
            aria-label="Paramètres"
            aria-expanded={menu === "prefs"}
            onClick={() => toggle("prefs")}
          >
            <Settings />
          </button>
        </div>
        {menu === "prefs" && (
          <MapPreferences settings={settings} configure={configure} />
        )}
        {menu === "simulation" && (
          <SimulationControls
            paused={paused}
            rate={rate}
            setRate={setRate}
            setPaused={setPaused}
          />
        )}
      </header>
      <main>
        <FlightFilters
          filter={filter}
          onChange={(i) => {
            setFilter(i);
            setFollowing(false);
            if (i && selected?.status !== i) setSelected(null);
          }}
        />
        <FlightPanel
          panel={panel}
          flight={selected}
          settings={settings}
          now={now}
          elapsed={elapsed}
          close={() => choose(null)}
          following={following}
          toggleFollow={() => setFollowing(!following)}
          showInfo={menu === "tip"}
          toggleInfo={() => toggle("tip")}
        />
        <FlightMap
          flights={visible}
          selected={selected}
          select={choose}
          following={following}
          stopFollowing={() => setFollowing(false)}
          settings={settings}
          time={time}
          listOpen={menu === "flightlist"}
          toggleList={() => toggle("flightlist")}
          panel={panel}
        />
        {menu === "flightlist" && (
          <div id="flightlist" className="popover">
            <h2>
              {visible.length} vols
              <button
                className="square"
                aria-label="Fermer la liste"
                onClick={() => setMenu(null)}
              >
                <X />
              </button>
            </h2>
            {visible.map((f) => (
              <FlightRow key={f.no} f={f} select={choose} />
            ))}
          </div>
        )}
      </main>
      <svg
        width="0"
        height="0"
        style={{ position: "absolute" }}
        aria-hidden="true"
      >
        <defs>
          <path
            id="jet"
            d="M16 .4c1.3 0 2 2 2.1 3.6l.3 7 11 7.1c.7.5 1 1 1 1.8v1L18.3 17l-.6 9.5 4 3v1.7L16 29.7l-5.7 1.5v-1.7l4-3-.6-9.5-12.1 3.9v-1c0-.8.3-1.3 1-1.8l11-7.1.3-7C14 2.4 14.7.4 16 .4Z"
          />
        </defs>
      </svg>
    </>
  );
}
