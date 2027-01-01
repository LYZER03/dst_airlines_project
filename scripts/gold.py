"""Bilan des mouvements CDG 2026 et de leur présence dans les données ML."""

import argparse
import os
import sys
from contextlib import closing


SUMMARY = """
SELECT MIN(m.target_date), MAX(m.target_date), COUNT(*),
       COUNT(*) FILTER (WHERE m.is_eligible),
       COUNT(f.movement_id),
       COUNT(*) FILTER (WHERE m.is_eligible AND m.is_delayed = 1),
       COUNT(*) FILTER (WHERE m.is_eligible AND f.movement_id IS NULL),
       COUNT(*) FILTER (WHERE NOT m.is_eligible AND f.movement_id IS NOT NULL)
FROM dst_gold.gold_movements AS m
LEFT JOIN dst_gold.gold_ml_features_v2 AS f USING (movement_id)
"""

EXCLUSIONS = """
SELECT exclusion_reason, COUNT(*), MIN(movement_id)
FROM dst_gold.gold_movements
WHERE NOT is_eligible
GROUP BY exclusion_reason
ORDER BY COUNT(*) DESC, exclusion_reason
"""

REASONS = {
    "cancelled": "Vol annulé",
    "diverted": "Vol dérouté",
    "surface": "Transport terrestre",
    "review_2c": "Transporteur 2C à vérifier",
    "missing_times": "Horaire manquant",
    "missing_segment": "Segment CDG absent",
    "ambiguous_segment": "Plusieurs segments CDG possibles",
}


def report(cursor):
    cursor.execute(SUMMARY)
    start, end, total, eligible, features, delayed, missing, unexpected = cursor.fetchone()
    if not total:
        print("Aucun mouvement. Vérifiez le lot chargé dans Gold.")
        return 1

    rate = f"{100 * delayed / eligible:.1f} %".replace(".", ",") if eligible else "non calculable"
    print(f"CDG du {start} au {end} (dates extrêmes du lot)")
    print(f"Mouvements : {total} | Éligibles : {eligible} | Exclus : {total - eligible}")
    print(f"Lignes ML : {features}")
    print(f"Retards de plus de 15 min parmi les éligibles : {delayed} sur {eligible} ({rate})")
    cursor.execute(EXCLUSIONS)
    for reason, count, example in cursor.fetchall():
        label = REASONS.get(reason, "Motif à vérifier")
        print(f"  {label} ({reason}) : {count} | exemple movement_id={example}")
    if missing or unexpected:
        print(f"Anomalies : {missing} éligible(s) sans ligne ML, {unexpected} exclu(s) dans le ML.")
        return 1
    print("Contrôle réussi. Seuls les mouvements éligibles ont une ligne ML, sans oubli.")
    return 0


def demo():
    """Trois cas fictifs du guide, sans accès réseau ni fichier de données."""
    import sqlite3

    print("EXEMPLE FICTIF | Aucune connexion à PostgreSQL")
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            ATTACH ':memory:' AS dst_gold;
            CREATE TABLE dst_gold.gold_movements (
                movement_id INTEGER, target_date TEXT, is_eligible BOOLEAN,
                is_delayed INTEGER, exclusion_reason TEXT
            );
            INSERT INTO dst_gold.gold_movements VALUES
                (1, '2026-12-21', TRUE, 1, NULL),
                (2, '2026-12-21', TRUE, 0, NULL),
                (3, '2026-12-21', FALSE, NULL, 'cancelled');
            CREATE TABLE dst_gold.gold_ml_features_v2 (movement_id INTEGER);
            INSERT INTO dst_gold.gold_ml_features_v2 VALUES (1), (2);
            PRAGMA query_only = ON;
        """)
        return report(db.cursor())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Utiliser trois mouvements fictifs.")
    if parser.parse_args(argv).demo:
        return demo()

    if os.getenv("DST_GOLD_TRANSPORT", "loopback") == "loopback" and not os.getenv(
        "DST_GOLD_TEST_PORT"
    ):
        print(
            "DST_GOLD_TEST_PORT absent. Indiquez le port local de la base de test "
            "ou du tunnel SSH. Pour essayer hors ligne, ajoutez --demo.",
            file=sys.stderr,
        )
        return 2

    try:
        from shared.gold_reader import GoldUnavailable, gold_session
    except ModuleNotFoundError as error:
        if error.name != "psycopg2":
            raise
        print(
            "Pilote PostgreSQL absent. Exécutez python -m pip install psycopg2-binary "
            "dans l’environnement actif.",
            file=sys.stderr,
        )
        return 2

    try:
        with gold_session("dst_gold_cli") as db, db.cursor() as cursor:
            print("Lecture seule | dst_gold_test")
            return report(cursor)
    except GoldUnavailable as error:
        print(str(error) or "Vérifiez DST_GOLD_TRANSPORT et le compte de lecture.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
