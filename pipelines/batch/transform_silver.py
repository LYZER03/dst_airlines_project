"""Ancienne commande Silver 2025. Pour CDG 2026, voir le dossier silver/."""

import sys

from pipelines.batch.legacy_2025.transform_silver import main

if __name__ == "__main__":
    print("Pipeline 2025 : confirmation requise pour remplacer silver_flights.", file=sys.stderr)
    main()
