"use client";
import { useState, type CSSProperties } from "react";
import {
  Clock,
  PlaneLanding,
  Timer,
  GitFork,
  ChartNoAxesCombined,
  CircleCheck,
  CircleX,
  ListChecks,
  TriangleAlert,
  CalendarClock,
  CloudSun,
  Radar,
  BadgeCheck,
  type LucideIcon,
} from "lucide-react";
import { flows } from "./flows";
import { Mark } from "./Marks";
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
const icons: Record<string, LucideIcon> = {
  "13 h 00": Timer,
  "14 h 00": Clock,
  "14 h 18": PlaneLanding,
  "Classe 1": GitFork,
  "Écart réel": ChartNoAxesCombined,
  Classification: GitFork,
  Régression: ChartNoAxesCombined,
  "Contrôles de collecte": ListChecks,
  "Journée validée": CircleCheck,
  "Écart détecté": TriangleAlert,
  "Segment CDG": CalendarClock,
  "Heure météo": CloudSun,
  "Vol observé": Radar,
  Éligible: CircleCheck,
  Exclu: CircleX,
  Validation: BadgeCheck,
};
const notes: Record<string, string> = {
  "AF-KLM":
    "Les horaires prévus et réels fournissent la référence pour calculer le retard à CDG.",
  "Open-Meteo":
    "Les relevés horaires décrivent les conditions météo à CDG au moment du vol.",
  OpenSky:
    "Les observations de trajectoire permettent de vérifier le passage d’un appareil quand la correspondance est unique.",
  Horaires:
    "MongoDB conserve les horaires AF-KLM avec la date, le sens et l’identifiant du mouvement.",
  Météo:
    "MongoDB conserve les relevés horaires. Vérifie la couverture de la journée avant le rapprochement.",
  Observations:
    "Les trajectoires brutes sont rapprochées des mouvements AF-KLM dans la couche Silver.",
  Indicateurs:
    "Les agrégats décrivent le trafic, les liaisons et les retards observés.",
  "Variables ML":
    "La table d’apprentissage doit respecter l’heure à laquelle la prédiction est faite.",
  Classification:
    "Le modèle estime la probabilité d’un retard strictement supérieur à 15 minutes.",
  Régression:
    "Le modèle estime le retard en minutes. L’erreur absolue mesure l’écart avec la durée observée.",
};
function Wires({
  from,
  to,
  index,
  parallel,
}: {
  from: number;
  to: number;
  index: number;
  parallel?: boolean;
}) {
  const count = parallel ? to : Math.max(from, to);
  return (
    <svg
      className="dfWires"
      viewBox="0 0 600 44"
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      {Array.from({ length: count }, (_, j) => {
        const x = from === 1 ? 300 : ((j + 0.5) * 600) / from;
        const end = to === 1 ? 300 : ((j + 0.5) * 600) / to;
        const sign = Math.sign(end - x);
        const d =
          x === end
            ? "M" + x + " 0V44"
            : `M${x} 0 V14 l${8 * sign} 8 H${end - 8 * sign} l${8 * sign} 8 V44`;
        return (
          <g
            key={j}
            style={
              { "--phase": (index - 1) * 0.84 - 3.36 + "s" } as CSSProperties
            }
          >
            <path d={d} className="dfTrace" />
            <path d={d} pathLength="100" className="dfTrail" />
            <path d={d} pathLength="100" className="dfCurrent" />
            <path d={`M${end - 4} 37l4 4 4-4`} className="dfArrow" />
          </g>
        );
      })}
    </svg>
  );
}
export default function Flow({ name }: { name: string }) {
  const [title, stages] = flows[name];
  const [[step, node], choose] = useState([0, 0]);
  const [nodes, heading, body] = stages[step];
  const [label, detail] = nodes[node];
  return (
    <section className="dstFlow" aria-label={title}>
      <div className="dfHead">
        <b>{title}</b>
        <span>Sélectionne un bloc pour voir son rôle</span>
      </div>
      <div className="dfGraph">
        {stages.map(([row, caption, , parallel], i) => (
          <div key={caption}>
            {i > 0 && (
              <Wires
                from={stages[i - 1][0].length}
                to={row.length}
                index={i}
                parallel={parallel}
              />
            )}
            <div className="dfRow" data-count={row.length}>
              {row.map(([key, sub], j) => {
                const Icon = icons[key];
                return (
                  <div key={key} className="dfCell">
                    <button
                      type="button"
                      aria-pressed={i === step && j === node}
                      onClick={(e) => {
                        choose([i, j]);
                        const info = e.currentTarget
                          .closest(".dstFlow")
                          ?.querySelector(".dfNote");
                        if (info && info.getBoundingClientRect().top < 60)
                          info.scrollIntoView({ block: "start" });
                      }}
                    >
                      <span className="dfMark" aria-hidden="true">
                        {Icon ? <Icon /> : <Mark label={key} detail={sub} />}
                      </span>
                      <span>
                        <b>{key}</b>
                        <em>
                          {sub.split("_").map((part, k) =>
                            k ? (
                              <span key={k}>
                                _<wbr />
                                {part}
                              </span>
                            ) : (
                              part
                            ),
                          )}
                        </em>
                      </span>
                    </button>
                  </div>
                );
              })}
            </div>
          </div>
        ))}
      </div>
      <div className="dfPanel">
        <div className="dfNote" aria-live="polite">
          <small>
            Étape {step + 1} / {stages.length}
          </small>
          <b>{nodes.length > 1 ? label : heading}</b>
          {nodes.length > 1 && <code>{detail}</code>}
          <div>{notes[label] || body}</div>
          {notes[label] && <p>{body}</p>}
        </div>
        <div className="dfExample">{examples[name]}</div>
      </div>
    </section>
  );
}
