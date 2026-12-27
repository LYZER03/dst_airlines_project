"use client";

import { useState } from "react";
import type { ApiClient } from "../lib/api";
import Dashboard from "./Dashboard";
import FlightHistory from "./FlightHistory";
import RouteMap from "./RouteMap";
import PredictionPanel from "./PredictionPanel";
import WeatherPanel from "./WeatherPanel";
import css from "./FlightHistory.module.css";

export default function HistoryViews({ api }: { api: ApiClient }) {
  const [view, setView] = useState<"summary" | "flights" | "map" | "predict" | "weather">("summary");
  return (
    <>
      <div role="group" aria-label="Vue historique" className={css.switcher}>
        <button aria-pressed={view === "summary"} onClick={() => setView("summary")}>
          Indicateurs
        </button>
        <button aria-pressed={view === "flights"} onClick={() => setView("flights")}>
          Vols
        </button>
        <button aria-pressed={view === "map"} onClick={() => setView("map")}>
          Carte
        </button>
        <button aria-pressed={view === "predict"} onClick={() => setView("predict")}>
          Prédiction
        </button>
        <button aria-pressed={view === "weather"} onClick={() => setView("weather")}>
          Météo
        </button>
      </div>
      {view === "summary" && <Dashboard api={api} />}
      {view === "flights" && <FlightHistory api={api} />}
      {view === "map" && <RouteMap api={api} />}
      {view === "predict" && <PredictionPanel api={api} />}
      {view === "weather" && <WeatherPanel api={api} />}
    </>
  );
}
