import { Play, Pause } from "lucide-react";
import Link from "next/link";
import styles from "./HistorySession.module.css";
type Controls = {
  paused: boolean;
  rate: number;
  setRate: (value: number) => void;
  setPaused: (value: boolean) => void;
};
export function SimulationControls({
  paused,
  rate,
  setRate,
  setPaused,
}: Controls) {
  return (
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
          <button key={n} aria-pressed={n === rate} onClick={() => setRate(n)}>
            {n}×
          </button>
        ))}
      </div>
      <small>
        Le temps et les positions évoluent à la vitesse choisie. Les vols se
        répètent à l’arrivée.
      </small>
      <Link href="/historique" className={styles.entry}>
        Accéder à l’historique CDG
      </Link>
      <Link href="/documentation" className={styles.entry}>
        Documentation
      </Link>
    </section>
  );
}
