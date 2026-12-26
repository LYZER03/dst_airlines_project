import { useEffect, useMemo, type RefObject, type CSSProperties } from "react";
import { Search, X } from "lucide-react";
import {
  flights,
  airports,
  colors,
  labels,
  matches,
  type Flight,
} from "../lib/flights";
export function FlightRow({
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

type SearchProps = {
  search: RefObject<HTMLInputElement | null>;
  open: boolean;
  showResults: () => void;
  choose: (flight: Flight) => void;
  query: string;
  cursor: number;
  setQuery: (q: string) => void;
  setCursor: (i: number) => void;
};

export function FlightSearch({
  search,
  open,
  showResults,
  choose,
  query,
  cursor,
  setQuery,
  setCursor,
}: SearchProps) {
  const results = useMemo(
    () => flights.filter((f) => matches(f, query)),
    [query],
  );
  useEffect(() => {
    if (open)
      document
        .querySelector("#results .active")
        ?.scrollIntoView({ block: "nearest" });
  }, [open, cursor]);
  return (
    <div className="searchbox">
      <Search />
      <input
        type="search"
        ref={search}
        aria-label="Rechercher un vol, une compagnie ou un aéroport"
        placeholder="Rechercher un vol, une compagnie, un aéroport…"
        autoComplete="off"
        aria-controls="results"
        aria-expanded={open}
        value={query}
        onFocus={() => showResults()}
        onClick={() => showResults()}
        onChange={(e) => {
          setQuery(e.target.value);
          setCursor(-1);
          showResults();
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
      {open && (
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
              Aucun vol trouvé. Essayez un numéro de vol, une compagnie ou une
              ville.
            </div>
          )}
        </div>
      )}
    </div>
  );
}
