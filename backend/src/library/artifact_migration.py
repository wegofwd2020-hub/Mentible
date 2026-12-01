"""Legacy artifact path migration (one-off, #670 follow-up).

Before the hashed layout (see `artifact_store.artifact_path`), a book's file lived at
`<store>/<_safe(book_id)>/<fmt>.<ext>`. `_safe` collapses punctuation, so distinct ids such
as `a.b` and `a-b` shared a folder. When two such books published the same format, the
second write overwrote the first book's file, and both rows still point at it.

This module decides what to do with each legacy row. It is pure: callers pass in a
`read` function, so the rules can be tested without a database or disk.

Decisions per row:
- ALREADY_NEW     stored at the new hashed path; nothing to do.
- UNIQUE_LEGACY   legacy path shared with no other row; safe where it is. Left alone.
- MOVE            file bytes match this row's content_hash, so this row owns the file.
                  Copy it to the new path and repoint the row.
- LOST            file bytes do not match: another book overwrote it. The row would serve
                  the wrong book's content. Remove the row so downloads 404 until the
                  author republishes.
- MISSING         the file is gone. Remove the row for the same reason as LOST.
- UNKNOWN_LAYOUT  storage_path is neither layout. Report only; never touch.
"""

from __future__ import annotations

import hashlib
import os
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import StrEnum

from backend.config import settings
from backend.src.library import artifact_store


class Action(StrEnum):
    ALREADY_NEW = "already_new"
    UNIQUE_LEGACY = "unique_legacy"
    MOVE = "move"
    LOST = "lost"
    MISSING = "missing"
    UNKNOWN_LAYOUT = "unknown_layout"


@dataclass(frozen=True)
class StoredRow:
    book_id: str
    fmt: str
    storage_path: str
    content_hash: str  # "sha256:<hex>", as written by artifact_store.content_hash


@dataclass(frozen=True)
class Decision:
    row: StoredRow
    action: Action
    new_path: str | None  # set for MOVE only


def legacy_path(book_id: str, fmt: str) -> str:
    """The pre-hash layout, kept only to recognise old rows."""
    ext = {"epub": "epub", "pdf": "pdf"}.get(fmt, "bin")
    return os.path.join(settings.artifact_store_dir, artifact_store._safe(book_id), f"{fmt}.{ext}")


def plan(rows: Iterable[StoredRow], read: Callable[[str], bytes | None]) -> list[Decision]:
    rows = list(rows)

    by_path: dict[str, list[StoredRow]] = defaultdict(list)
    for r in rows:
        if not _is_new(r) and _is_legacy(r):
            by_path[r.storage_path].append(r)

    decisions: list[Decision] = []
    for r in rows:
        if _is_new(r):
            decisions.append(Decision(r, Action.ALREADY_NEW, None))
        elif not _is_legacy(r):
            decisions.append(Decision(r, Action.UNKNOWN_LAYOUT, None))
        elif len(by_path[r.storage_path]) == 1:
            decisions.append(Decision(r, Action.UNIQUE_LEGACY, None))
        else:
            decisions.append(_decide_shared(r, read))
    return decisions


def _decide_shared(r: StoredRow, read: Callable[[str], bytes | None]) -> Decision:
    data = read(r.storage_path)
    if data is None:
        return Decision(r, Action.MISSING, None)
    if "sha256:" + hashlib.sha256(data).hexdigest() == r.content_hash:
        return Decision(r, Action.MOVE, artifact_store.artifact_path(r.book_id, r.fmt))
    return Decision(r, Action.LOST, None)


def _is_new(r: StoredRow) -> bool:
    return r.storage_path == artifact_store.artifact_path(r.book_id, r.fmt)


def _is_legacy(r: StoredRow) -> bool:
    return r.storage_path == legacy_path(r.book_id, r.fmt)


def summarize(decisions: Iterable[Decision]) -> dict[str, int]:
    counts: dict[str, int] = {a.value: 0 for a in Action}
    for d in decisions:
        counts[d.action.value] += 1
    return counts


async def load_rows(
    conn,
) -> list[StoredRow]:  # asyncpg.Connection; typed loosely to keep this module import-light
    rows = await conn.fetch(
        "SELECT book_id, format, storage_path, content_hash FROM published_artifact"
    )
    return [
        StoredRow(r["book_id"], r["format"], r["storage_path"], r["content_hash"]) for r in rows
    ]


async def apply(conn, decisions: list[Decision]) -> dict[str, int]:
    """Carry out the plan. Order is safe at every step: the new file is written before its
    row is repointed, and an old file is deleted only after no row references it.
    Returns counts of what was done."""
    done: dict[str, int] = {"moved": 0, "removed_rows": 0, "deleted_files": 0}
    shared_old: set[str] = set()

    for d in decisions:
        r = d.row
        if d.action is Action.MOVE:
            data = artifact_store.read_artifact(r.storage_path)
            if data is None:  # vanished since planning; leave the row for the next run
                continue
            new_path = artifact_store.store_artifact(r.book_id, r.fmt, data)
            async with conn.transaction():
                await conn.execute(
                    "UPDATE published_artifact SET storage_path = $4 "
                    "WHERE book_id = $1 AND format = $2 AND storage_path = $3",
                    r.book_id,
                    r.fmt,
                    r.storage_path,
                    new_path,
                )
            done["moved"] += 1
            shared_old.add(r.storage_path)
        elif d.action in (Action.LOST, Action.MISSING):
            await conn.execute(
                "DELETE FROM published_artifact WHERE book_id = $1 AND format = $2 "
                "AND storage_path = $3",
                r.book_id,
                r.fmt,
                r.storage_path,
            )
            done["removed_rows"] += 1
            shared_old.add(r.storage_path)

    for old in shared_old:
        still = await conn.fetchval(
            "SELECT count(*) FROM published_artifact WHERE storage_path = $1", old
        )
        if still == 0 and os.path.exists(old):
            artifact_store.delete_artifacts([old])
            done["deleted_files"] += 1
    return done
