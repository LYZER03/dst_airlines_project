"use client";
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
} from "react";
import {
  ChevronDown,
  Clock3,
  Pause,
  Play,
  Search,
  Settings,
  X,
} from "lucide-react";
import {
  airports,
  colors,
  defaults,
  flights,
  labels,
  matches,
  utc,
  type Flight,
} from "../lib/flights";
import FlightMap from "./FlightMap";
import FlightPanel from "./FlightPanel";

type Menu = "results" | "prefs" | "simulation" | "flightlist" | "tip" | null;

function useSimulation(rate: number, paused: boolean) {
  const time = useRef(0),
    start = useRef(0);
  const [clock, setClock] = useState({ now: 0, elapsed: 0 });
  useEffect(() => {
    if (!start.current) start.current = Date.now();
    let prev = performance.now(),
      frame = 0,
      last = -1;
    function tick(t: number) {
      if (!paused) time.current += (Math.max(0, t - prev) * rate) / 1000;
      prev = t;
      if (Math.floor(time.current) !== last) {
        last = Math.floor(time.current);
        setClock({
          now: start.current + time.current * 1000,
          elapsed: time.current,
        });
      }
      if (!paused) frame = requestAnimationFrame(tick);
    }
    tick(prev);
    return () => cancelAnimationFrame(frame);
  }, [rate, paused]);
  return { time, ...clock };
}
function FlightRow({
  f,
  select,
  active,
}: {
  f: Flight;
  select: (f: Flight) => void;
  active?: boolean;
}) {
  return (
    <button
      className={"result" + (active ? " active" : "")}
      style={{ "--status": colors[f.status] } as CSSProperties}
      onClick={() => select(f)}
    >
      <span className="dot" aria-label={labels[f.status]} />
      <span>
        <b>{f.no}</b>
        <small>{f.airline}</small>
      </span>
      <span>
        <b>
          {f.from} – {f.to}
        </b>
        <small>
          {airports[f.from][0]} – {airports[f.to][0]}
        </small>
      </span>
    </button>
  );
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
  const results = useMemo(
    () => flights.filter((f) => matches(f, query)),
    [query],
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
  useEffect(() => {
    if (menu === "results")
      document
        .querySelector("#results .active")
        ?.scrollIntoView({ block: "nearest" });
  }, [menu, cursor]);
  return (
    <>
      <header>
        <div className="brand">
          <img src="/brand.svg" alt="" width="44" height="44" />
          <b>DST</b> Airlines
        </div>
        <div className="searchbox">
          <Search />
          <input
            type="search"
            ref={search}
            aria-label="Rechercher un vol, une compagnie ou un aéroport"
            placeholder="Rechercher un vol, une compagnie, un aéroport…"
            autoComplete="off"
            aria-controls="results"
            aria-expanded={menu === "results"}
            value={query}
            onFocus={() => setMenu("results")}
            onClick={() => setMenu("results")}
            onChange={(e) => {
              setQuery(e.target.value);
              setCursor(-1);
              setMenu("results");
            }}
            onKeyDown={(e) => {
              if (!results.length) return;
              if (e.key === "Enter") {
                e.preventDefault();
                choose(results[Math.max(0, cursor)]);
              }
              if (["ArrowDown", "ArrowUp"].includes(e.key)) {
                e.preventDefault();
                setCursor(
                  e.key === "ArrowDown"
                    ? (cursor + 1) % results.length
                    : cursor <= 0
                      ? results.length - 1
                      : cursor - 1,
                );
              }
            }}
          />
          {query ? (
            <button
              id="clear"
              aria-label="Effacer la recherche"
              onClick={() => {
                setQuery("");
                setCursor(-1);
                search.current?.focus();
              }}
            >
              <X />
            </button>
          ) : (
            <kbd>/</kbd>
          )}
          {menu === "results" && (
            <div id="results" className="popover">
              {results.length ? (
                results.map((f, i) => (
                  <FlightRow
                    key={f.no}
                    f={f}
                    active={cursor === i}
                    select={choose}
                  />
                ))
              ) : (
                <div className="empty">
                  Aucun vol trouvé. Essayez un numéro de vol, une compagnie ou
                  une ville.
                </div>
              )}
            </div>
          )}
        </div>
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
          <section
            id="prefs"
            className="popover"
            aria-label="Paramètres de la carte"
          >
            <h2>Affichage</h2>
            {(
              [
                ["places", "Villes et pays"],
                ["terrain", "Relief"],
                ["numbers", "Numéros de tous les vols"],
              ] as const
            ).map(([id, title]) => (
              <label key={id}>
                {title}
                <input
                  type="checkbox"
                  checked={settings[id]}
                  onChange={(e) =>
                    configure({ ...settings, [id]: e.target.checked })
                  }
                />
              </label>
            ))}
            <label>
              Altitude
              <select
                value={settings.altunit}
                onChange={(e) =>
                  configure({ ...settings, altunit: e.target.value })
                }
              >
                <option>ft</option>
                <option>m</option>
              </select>
            </label>
            <label>
              Vitesse
              <select
                value={settings.spdunit}
                onChange={(e) =>
                  configure({ ...settings, spdunit: e.target.value })
                }
              >
                <option>km/h</option>
                <option>kt</option>
              </select>
            </label>
            <small>
              Les trajectoires, horaires et risques de retard sont simulés. Les
              heures sont en UTC.
            </small>
            <a href="/credits.html" target="_blank" rel="noopener">
              Crédits cartographiques
            </a>
          </section>
        )}
        {menu === "simulation" && (
          <section
            id="simulation"
            className="popover"
            aria-label="Commandes de simulation"
          >
            <h2>Simulation des vols</h2>
            <button id="pause" onClick={() => setPaused(!paused)}>
              {paused ? (
                <>
                  <Play />
                  Reprendre
                </>
              ) : (
                <>
                  <Pause />
                  Mettre en pause
                </>
              )}
            </button>
            <p>Vitesse de simulation</p>
            <div id="speeds">
              {[1, 5, 20, 60].map((n) => (
                <button
                  key={n}
                  aria-pressed={n === rate}
                  onClick={() => setRate(n)}
                >
                  {n}×
                </button>
              ))}
            </div>
            <small>
              Le temps et les positions évoluent à la vitesse choisie. Les vols
              se répètent à l’arrivée.
            </small>
          </section>
        )}
      </header>
      <main>
        <nav id="filters" aria-label="Filtrer par risque de retard">
          {labels.map((label, i) => (
            <button
              key={i}
              style={{ "--status": colors[i] } as CSSProperties}
              aria-pressed={filter === i}
              onClick={() => {
                setFilter(i);
                setFollowing(false);
                if (i && selected?.status !== i) setSelected(null);
              }}
            >
              {i !== 0 && <span className="dot" />}
              {label}
              <b>{flights.filter((f) => !i || f.status === i).length}</b>
            </button>
          ))}
        </nav>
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
