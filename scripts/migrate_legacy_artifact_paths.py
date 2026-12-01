#!/usr/bin/env python3
"""One-off: move Author Commons artifacts off the legacy shared-folder layout (#670).

Dry run by default. Prints what would happen, one line per legacy row, and changes nothing.

Needs the backend's environment (the same one the API runs with: BYOK_MASTER_KEY,
SYSTEM_OWNER_SECRET, and so on, as backend/config.py requires), plus:

    DATABASE_URL=... ARTIFACT_STORE_DIR=... python scripts/migrate_legacy_artifact_paths.py
    DATABASE_URL=... ARTIFACT_STORE_DIR=... python scripts/migrate_legacy_artifact_paths.py --apply

Before --apply:
  1. Stop publish jobs (no export/publish job may be running).
  2. Back up the artifact store:  cp -a "$ARTIFACT_STORE_DIR" "$ARTIFACT_STORE_DIR.bak-$(date +%F)"
  3. Read the dry-run output. LOST and MISSING rows will be removed, so their books stop
     downloading until the author republishes. Tell those authors.

Only rows at the legacy path are touched. Rows already at the hashed layout are left alone.
Run it again after --apply and the second dry run should show no MOVE, LOST, or MISSING.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import asyncpg  # noqa: E402

from backend.src.library import artifact_migration as am  # noqa: E402
from backend.src.library import artifact_store  # noqa: E402


async def main(apply: bool) -> int:
    dsn = os.environ.get("DATABASE_URL", "")
    if not dsn:
        print("DATABASE_URL is not set", file=sys.stderr)
        return 2
    conn = await asyncpg.connect(dsn)
    try:
        rows = await am.load_rows(conn)
        decisions = am.plan(rows, artifact_store.read_artifact)
        counts = am.summarize(decisions)
        print("mode:", "APPLY" if apply else "dry-run")
        for k in sorted(counts):
            print(f"  {k:16} {counts[k]}")
        for d in decisions:
            if d.action in (am.Action.ALREADY_NEW, am.Action.UNIQUE_LEGACY):
                continue
            print(
                f"{d.action.value:8} book={d.row.book_id} fmt={d.row.fmt} path={d.row.storage_path}"
            )
        if apply:
            done = await am.apply(conn, decisions)
            print("applied:", done)
        return 0
    finally:
        await conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--apply", action="store_true", help="make the changes (default: dry run)"
    )
    args = parser.parse_args()
    raise SystemExit(asyncio.run(main(args.apply)))
