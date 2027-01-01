"""Ancienne commande Gold 2025. Pour CDG 2026, voir le dossier gold/."""

import sys

from pipelines.batch.legacy_2025.build_gold import main

if __name__ == "__main__":
    print("Pipeline 2025 : confirmation requise pour remplacer gold_ml_features.", file=sys.stderr)
    main()
