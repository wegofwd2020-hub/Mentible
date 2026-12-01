"""Account deletion removes the owner's Author Commons listings and published files
(spec §9, ADR-014 D8). Runs against a real Postgres; skipped when DATABASE_URL is unset."""

from __future__ import annotations

import os
import uuid

import asyncpg
import pytest
import pytest_asyncio

from backend.config import settings
from backend.main import app
from backend.src.accounts.deps import require_active_user
from backend.src.auth.principal import Principal
from backend.src.library import artifact_store, commons_repo, published_repo

DSN = os.environ.get("DATABASE_URL", "")
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not DSN, reason="DATABASE_URL not set")]


@pytest.fixture
def owner_sub():
    return f"purge-{uuid.uuid4().hex[:10]}"


@pytest.fixture
def book_id():
    return f"purge-{uuid.uuid4().hex[:12]}"


@pytest_asyncio.fixture
async def pool(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "artifact_store_dir", str(tmp_path))
    p = await asyncpg.create_pool(DSN, min_size=1, max_size=2)
    app.state.db = p
    try:
        yield p
    finally:
        app.state.db = None
        await p.close()


@pytest.fixture(autouse=True)
def _clear_override():
    yield
    app.dependency_overrides.pop(require_active_user, None)


async def _seed(pool, owner_sub, book_id):
    """An account with a live listing and its stored EPUB. Returns the file path."""
    async with pool.acquire() as c:
        await c.execute(
            "INSERT INTO account (idp_sub, email) VALUES ($1, $2) ON CONFLICT DO NOTHING",
            owner_sub,
            f"{owner_sub}@example.org",
        )
        path = artifact_store.store_artifact(book_id, "epub", b"epub-bytes")
        await published_repo.claim_or_check_owner(c, book_id=book_id, sub=owner_sub)
        await published_repo.upsert(
            c,
            book_id=book_id,
            fmt="epub",
            content_hash=artifact_store.content_hash(b"epub-bytes"),
            size_bytes=10,
            filename="book.epub",
            storage_path=path,
            published_by_sub=owner_sub,
        )
        await commons_repo.upsert_publish(
            c,
            book_id=book_id,
            owner_sub=owner_sub,
            title="Algebra",
            author_name="Ada",
            account_name="acme",
            description=None,
            language="en",
            cover_svg=None,
            fmt="epub",
            bump_version=True,
        )
    return path


async def test_self_delete_removes_listing_files_and_claims(client, pool, owner_sub, book_id):
    path = await _seed(pool, owner_sub, book_id)
    app.dependency_overrides[require_active_user] = lambda: Principal(
        sub=owner_sub, email=f"{owner_sub}@example.org", issuer="https://test"
    )
    resp = await client.delete("/api/v1/account")
    assert resp.status_code == 204, resp.text

    async with pool.acquire() as c:
        assert await commons_repo.get_entry(c, book_id) is None
        assert (
            await c.fetchval("SELECT count(*) FROM published_artifact WHERE book_id=$1", book_id)
            == 0
        )
        assert (
            await c.fetchval("SELECT count(*) FROM published_book_owner WHERE book_id=$1", book_id)
            == 0
        )
        assert await c.fetchval("SELECT count(*) FROM account WHERE idp_sub=$1", owner_sub) == 0
    assert artifact_store.read_artifact(path) is None


async def test_delete_leaves_other_owners_listings_alone(client, pool, owner_sub, book_id):
    await _seed(pool, owner_sub, book_id)
    other_sub = f"{owner_sub}-other"
    other_book = f"{book_id}-other"
    async with pool.acquire() as c:
        await c.execute(
            "INSERT INTO account (idp_sub, email) VALUES ($1, $2)", other_sub, "o@example.org"
        )
        await commons_repo.upsert_publish(
            c,
            book_id=other_book,
            owner_sub=other_sub,
            title="Other",
            author_name="Bo",
            account_name="beta",
            description=None,
            language="en",
            cover_svg=None,
            fmt="epub",
            bump_version=True,
        )
    app.dependency_overrides[require_active_user] = lambda: Principal(
        sub=owner_sub, email=f"{owner_sub}@example.org", issuer="https://test"
    )
    assert (await client.delete("/api/v1/account")).status_code == 204
    async with pool.acquire() as c:
        assert await commons_repo.get_entry(c, other_book) is not None
        await c.execute("DELETE FROM author_commons_entry WHERE book_id=$1", other_book)
        await c.execute("DELETE FROM account WHERE idp_sub=$1", other_sub)


def test_delete_artifacts_refuses_paths_outside_store(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "artifact_store_dir", str(tmp_path / "store"))
    outside = tmp_path / "keep.epub"
    outside.write_bytes(b"x")
    artifact_store.delete_artifacts([str(outside)])
    assert outside.exists()  # never deleted: outside the store
