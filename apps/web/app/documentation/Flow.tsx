"use client";
import { useEffect, useState } from "react";
import { Play, Pause, RotateCcw, ArrowRight, ArrowLeft } from "lucide-react";
import { flows } from "./flows";
import "./flow.css";

const examples: Record<string, string> = {
  start:
    "18 minutes de retard à l’arrivée. Le vol franchit le seuil de 15 minutes.",
  pipeline:
    "La décision se prend à 13 h. L’arrivée à 14 h 18 ne sert qu’à vérifier la prédiction.",
  bronze:
    "Pour l’arrivée prévue à 14 h, commence par vérifier le journal AF-KLM des arrivées à CDG.",
  silver: "14 h 18 − 14 h 00 = 18 minutes. La cible is_delayed vaut 1.",
  gold: "À 13 h, un autre vol traité à 13 h 05 ne peut pas alimenter l’historique de cette liaison.",
  ml: "Si le modèle prévoyait 12 minutes, son erreur absolue serait de 6 minutes pour cette arrivée.",
};
export default function Flow({ name }: { name: string }) {
  const [title, stages] = flows[name];
  const [step, setStep] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, pace] = useState(6000);
  const last = stages.length - 1;
  function choose(i: number) {
    setPlaying(false);
    setStep(i);
  }
  useEffect(() => {
    if (!playing) return;
    const timer = setTimeout(() => {
      if (step + 1 >= last) setPlaying(false);
      setStep(Math.min(last, step + 1));
    }, speed);
    return () => clearTimeout(timer);
  }, [playing, step, last, speed]);
  return (
    <section className="dstFlow" aria-label={title}>
      <div className="dfHead">
        <b>{title}</b>
        <select
          aria-label="Durée par étape"
          value={speed}
          onChange={(e) => pace(Number(e.target.value))}
        >
          <option value={3000}>3 s</option>
          <option value={6000}>6 s</option>
          <option value={10000}>10 s</option>
        </select>
        <button
          type="button"
          onClick={() => {
            if (!playing && step === last) setStep(0);
            setPlaying(!playing);
          }}
        >
          {playing ? (
            <>
              <Pause />
              Pause
            </>
          ) : step === last ? (
            <>
              <RotateCcw />
              Rejouer
            </>
          ) : (
            <>
              <Play />
              Lire
            </>
          )}
        </button>
      </div>
      <div className="dfGraph">
        {stages.map(([nodes, label, , parallel], i) => {
          const from = i ? stages[i - 1][0].length : 0;
          const n = nodes.length;
          const edges = parallel ? n : Math.max(from, n);
          return (
            <div
              key={label}
              data-state={i === step ? "current" : i < step ? "past" : "future"}
            >
              {i > 0 && (
                <svg
                  viewBox="0 0 600 36"
                  preserveAspectRatio="none"
                  aria-hidden="true"
                >
                  {Array.from({ length: edges }, (_, j) => {
                    const x = from === 1 ? 300 : ((j + 0.5) * 600) / from;
                    const y = n === 1 ? 300 : ((j + 0.5) * 600) / n;
                    const d =
                      "M" + x + " 0 C" + x + " 18 " + y + " 12 " + y + " 31";
                    return (
                      <g key={j}>
                        <path d={d} />
                        <path d={d} pathLength="100" className="dfPulse" />
                        <path d={"M" + (y - 5) + " 28 l5 6 5 -6"} />
                      </g>
                    );
                  })}
                </svg>
              )}
              <button
                type="button"
                className="dfRow"
                aria-pressed={i === step}
                onClick={(event) => {
                  choose(i);
                  const controls = event.currentTarget
                    .closest(".dstFlow")
                    ?.querySelector(".dfControls");
                  if (controls && controls.getBoundingClientRect().top < 64)
                    controls.scrollIntoView({ block: "start" });
                }}
              >
                {nodes.map(([heading, sub]) => (
                  <span key={heading}>
                    <b>{heading}</b>
                    <em>
                      {sub.split("_").map((part, k) =>
                        k ? (
                          <i style={{ fontStyle: "normal" }} key={k}>
                            _<wbr />
                            {part}
                          </i>
                        ) : (
                          part
                        ),
                      )}
                    </em>
                  </span>
                ))}
              </button>
            </div>
          );
        })}
      </div>
      <div className="dfPanel">
        <div className="dfControls">
          <button
            type="button"
            disabled={!step}
            onClick={() => choose(step - 1)}
            aria-label="Étape précédente"
          >
            <ArrowLeft />
          </button>
          <span>
            Étape {step + 1} / {stages.length}
          </span>
          <button
            type="button"
            disabled={step === last}
            onClick={() => choose(step + 1)}
            aria-label="Étape suivante"
          >
            <ArrowRight />
          </button>
        </div>
        <div className="dfNote" aria-live={playing ? "off" : "polite"}>
          <b>{stages[step][1]}</b>
          <div>{stages[step][2]}</div>
        </div>
        <div className="dfExample">{examples[name]}</div>
      </div>
    </section>
  );
}
