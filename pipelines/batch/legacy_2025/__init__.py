"""Commandes historiques de reconstruction sur copie isolée."""

import argparse


def confirm_replacement(destination, argv):
    parser = argparse.ArgumentParser(
        description=f"Pipeline 2025. Remplace {destination} dans la base configurée. "
        "Vérifiez que la cible est une copie isolée avant de confirmer.",
        allow_abbrev=False,
    )
    parser.add_argument(
        "--confirm-replace",
        required=True,
        choices=[destination],
        help="Nom exact de la collection ou de la table à remplacer",
    )
    parser.parse_args(argv)
