"""Applying the legacy artifact migration against a real Postgres (CI runs it).

Two books share one legacy file. The owner's row is repointed at its new path, the
overwritten row is removed, and the shared legacy file is deleted."""

from __future__ import annotations

import hashlib
import os

import asyncpg
import pytest

from backend.config import settings
from backend.src.library import artifact_migration as am
from backend.src.library import artifact_store

DSN = os.environ.get("DATABASE_URL", "")
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not DSN, reason="DATABASE_URL not set")]


def _h(b: bytes) -> str:
    return "sha256:" + hashlib.sha256(b).hexdigest()


async def test_apply_moves_owner_and_drops_overwritten_row(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "artifact_store_dir", str(tmp_path))
    owner, other = "mig.a.b", "mig-a-b"
    shared = am.legacy_path(owner, "epub")
    os.makedirs(os.path.dirname(shared), exist_ok=True)
    with open(shared, "wb") as f:
        f.write(b"other-bytes")  # the second writer's bytes are on disk

    conn = await asyncpg.connect(DSN)
    try:
        await conn.execute("DELETE FROM published_artifact WHERE book_id IN ($1, $2)", owner, other)
        for book, data in ((owner, b"owner-bytes"), (other, b"other-bytes")):
            await conn.execute(
                "INSERT INTO published_artifact (book_id, format, content_hash, size_bytes, "
                "filename, storage_path, published_by_sub) VALUES ($1,'epub',$2,10,'b.epub',$3,'mig')",
                book,
                _h(data),
                shared,
            )
        rows = [r for r in await am.load_rows(conn) if r.book_id in (owner, other)]
        decisions = am.plan(rows, artifact_store.read_artifact)
        assert {d.row.book_id: d.action for d in decisions} == {
            owner: am.Action.LOST,
            other: am.Action.MOVE,
        }

        done = await am.apply(conn, decisions)
        assert done["moved"] == 1 and done["removed_rows"] == 1
        left = await conn.fetch(
            "SELECT book_id, storage_path FROM published_artifact WHERE book_id IN ($1,$2)",
            owner,
            other,
        )
        assert [(r["book_id"], r["storage_path"]) for r in left] == [
            (other, artifact_store.artifact_path(other, "epub"))
        ]
        assert not os.path.exists(shared)  # nothing points at it any more
        assert (
            artifact_store.read_artifact(artifact_store.artifact_path(other, "epub"))
            == b"other-bytes"
        )

        # Second run is a no-op.
        again = am.plan(
            [r for r in await am.load_rows(conn) if r.book_id in (owner, other)],
            artifact_store.read_artifact,
        )
        assert all(d.action is am.Action.ALREADY_NEW for d in again)
    finally:
        await conn.execute("DELETE FROM published_artifact WHERE book_id IN ($1, $2)", owner, other)
        await conn.close()
