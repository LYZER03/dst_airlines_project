type Node = [label: string, detail: string];
type Stage = [
  nodes: Node[],
  title: string,
  explanation: string,
  parallel?: boolean,
];

const sources: Node[] = [
  ["AF-KLM", "Horaires"],
  ["Open-Meteo", "Météo"],
  ["OpenSky", "Trajectoires"],
];
const raw: Node[] = [
  ["Horaires", "bronze_schedules"],
  ["Météo", "bronze_weather"],
  ["Observations", "bronze_opensky"],
];
const storage: Stage = [
  raw,
  "Conserver les réponses dans MongoDB",
  "Chaque source alimente sa propre collection. Les observations et la météo enrichissent les horaires AF-KLM.",
  true,
];
const silver: Stage = [
  [["Silver", "silver_movements"]],
  "Retrouver le mouvement à CDG",
  "Silver choisit le segment CDG et rattache les observations disponibles. La différence entre heures réelle et prévue AF-KLM détermine le retard.",
];
const decisions: Stage = [
  [
    ["Indicateurs", "PostgreSQL"],
    ["Variables ML", "PostgreSQL"],
  ],
  "Séparer analyse et prédiction",
  "Les indicateurs décrivent les vols observés. Les variables de prédiction respectent l’heure de décision et excluent le résultat du vol courant.",
];
const tasks: Stage = [
  [
    ["Classification", "Plus de 15 min ?"],
    ["Régression", "Combien de minutes ?"],
  ],
  "Estimer deux résultats",
  "Le classifieur estime le risque de dépasser 15 minutes. Le régresseur estime l’écart en minutes. Les deux sorties se comparent aux résultats observés.",
];
export const flows: Record<string, [string, Stage[]]> = {
  start: [
    "Une arrivée à CDG",
    [
      [
        [["13 h 00", "Décision · H − 60"]],
        "Se placer une heure avant le vol",
        "Exemple fictif en UTC. À 13 h, on prépare une prédiction pour une arrivée prévue à 14 h avec les informations déjà disponibles.",
      ],
      [
        [["14 h 00", "Heure prévue"]],
        "Garder l’horaire de référence",
        "L’heure prévue sert de référence pour calculer l’écart. À ce stade du scénario, le vol n’est pas encore arrivé.",
      ],
      [
        [["14 h 18", "Arrivée réelle"]],
        "Observer le résultat",
        "Lorsque l’heure réelle est connue, Silver soustrait 14 h 00 à 14 h 18. Le retard observé est de 18 minutes.",
      ],
      [
        [
          ["Classe 1", "18 > 15 min"],
          ["Écart réel", "+18 minutes"],
        ],
        "Comparer aux prédictions",
        "Les deux valeurs sont les cibles observées. Elles servent à évaluer la prédiction effectuée à 13 h.",
      ],
    ],
  ],
  pipeline: [
    "Architecture des données",
    [
      [
        sources,
        "Collecter trois sources",
        "Suis les flèches de haut en bas. Chaque fournisseur envoie ses données vers une collection distincte dans MongoDB.",
      ],
      storage,
      silver,
      [
        [["Gold", "PostgreSQL · mouvements, indicateurs et variables"]],
        "Préparer les données Gold",
        "Les mouvements alimentent les indicateurs et les variables ML. Seules les lignes éligibles avec leurs cibles permettent un apprentissage supervisé.",
      ],
      tasks,
    ],
  ],
  bronze: [
    "P0 · Collecte",
    [
      [
        sources,
        "Identifier le fournisseur",
        "AF-KLM donne les horaires du vol, Open-Meteo les conditions à CDG et OpenSky les observations de trajectoire.",
      ],
      storage,
      [
        [["Contrôles de collecte", "Journaux · volumes · couverture"]],
        "Contrôler la journée",
        "Compare les volumes AF-KLM aux journaux par direction. Vérifie séparément les heures météo et les observations OpenSky.",
      ],
      [
        [
          ["Journée validée", "Vers Silver"],
          ["Écart détecté", "À examiner"],
        ],
        "Décider de la reprise",
        "Un journal AF-KLM incohérent bloque le contrôle Silver. Une observation OpenSky manquante doit être qualifiée séparément.",
      ],
    ],
  ],
  silver: [
    "P1 · Rapprochement",
    [
      [
        raw,
        "Partir du planning AF-KLM",
        "Les horaires constituent la base des mouvements. Les deux autres collections apportent du contexte.",
      ],
      [
        [
          ["Segment CDG", "Heures UTC"],
          ["Heure météo", "Couverture"],
          ["Vol observé", "Correspondance"],
        ],
        "Préparer les trois entrées",
        "Sélectionne le segment dans le bon sens, contrôle l’heure météo et vérifie que la correspondance OpenSky est unique.",
        true,
      ],
      silver,
      [
        [
          ["Éligible", "Retard calculé"],
          ["Exclu", "Motif conservé"],
        ],
        "Préserver les exclusions",
        "Les deux cas restent traçables. Un vol annulé ou sans heure réelle ne doit pas compter comme un vol à l’heure.",
      ],
    ],
  ],
  gold: [
    "P2 · Construction de Gold",
    [
      [
        [["Silver", "silver_movements"]],
        "Lire le lot validé",
        "Le bilan P1 permet de vérifier que la copie Silver correspond au périmètre à transformer.",
      ],
      [
        [["Mouvements", "gold_movements"]],
        "Conserver les faits",
        "La table relie chaque mouvement à son résultat observé ou au motif de son exclusion.",
      ],
      decisions,
      [
        [
          ["Analyse", "gold_daily_kpis"],
          ["Apprentissage", "gold_ml_features_v2"],
        ],
        "Choisir la bonne table",
        "Pour un taux journalier, divise les retards par les mouvements éligibles. Pour le modèle, vérifie les historiques de liaison connus avant la décision.",
        true,
      ],
    ],
  ],
  ml: [
    "P3 · Apprentissage et évaluation",
    [
      [
        [["Gold", "Variables et cibles éligibles"]],
        "Constituer le jeu de données",
        "Le module extract.py relie les variables au résultat observé par movement_id. Les cibles sont isolées des entrées du modèle.",
      ],
      [
        [["Apprentissage", "Plis temporels"]],
        "Apprendre sur le passé",
        "Le découpage suit decision_utc. Le modèle apprend à partir des périodes anciennes et le réglage respecte l’ordre temporel.",
      ],
      [
        [["Validation", "Choix des modèles"]],
        "Choisir avant le test",
        "Compare les candidats sur la validation puis fige les choix. La période de test reste à part.",
      ],
      [
        [
          ["Classification", "F1 · rappel"],
          ["Régression", "MAE · RMSE"],
        ],
        "Évaluer sur la période de test",
        "Le F1 combine précision et rappel. La MAE mesure l’erreur absolue moyenne en minutes. Les deux tâches sont évaluées sur le test final.",
      ],
      [
        [["Archive finale", "Fichiers JSON · MLflow en option"]],
        "Retrouver les preuves",
        "Le mode final enregistre les résultats. Avec --mlflow, retrouve aussi le run dans l’expérience dst_airlines_cdg_2026.",
      ],
    ],
  ],
};
