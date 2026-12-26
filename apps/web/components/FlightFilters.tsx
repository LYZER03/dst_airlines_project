import { type CSSProperties } from "react";
import { flights, labels, colors } from "../lib/flights";

const counts = labels.map(
  (_, i) => flights.filter((f) => !i || f.status === i).length,
);
export function FlightFilters({
  filter,
  onChange,
}: {
  filter: number;
  onChange: (value: number) => void;
}) {
  return (
    <nav id="filters" aria-label="Filtrer par risque de retard">
      {labels.map((label, i) => (
        <button
          key={i}
          style={{ "--status": colors[i] } as CSSProperties}
          aria-pressed={filter === i}
          onClick={() => onChange(i)}
        >
          {i !== 0 && <span className="dot" />}
          {label}
          <b>{counts[i]}</b>
        </button>
      ))}
    </nav>
  );
}
