"""Build or update the v2 knowledge base from the command line.

Usage (inside the api container or a local venv):
    python -m scripts.index_repo --mode full
    python -m scripts.index_repo --mode incremental
"""

from __future__ import annotations

import argparse
import json
import logging

from backend.logging_setup import configure_logging
from ingestion.indexer import default_indexer


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["full", "incremental"], default="incremental")
    parser.add_argument("--no-sync", action="store_true", help="do not fetch the clone first")
    args = parser.parse_args()
    configure_logging("INFO")
    indexer = default_indexer()
    if args.mode == "full":
        stats = indexer.full_index(sync=not args.no_sync)
    else:
        stats = indexer.incremental_index(sync=not args.no_sync)
    logging.getLogger("index").info("done")
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
