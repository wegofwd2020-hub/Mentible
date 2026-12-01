"""Author Commons takedown end to end: report → auto-flag → lock → restore/remove, against a
real Postgres. Skipped when DATABASE_URL is unset (CI runs it in the Postgres service)."""

from __future__ import annotations

import os
import uuid
from unittest.mock import AsyncMock, patch

import asyncpg
import pytest
import pytest_asyncio

from backend.config import settings
from backend.main import app
from backend.src.auth.deps import require_super_admin, require_user
from backend.src.auth.principal import Principal
from backend.src.library import artifact_store, commons_repo, published_repo, takedown_mail

DSN = os.environ.get("DATABASE_URL", "")
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not DSN, reason="DATABASE_URL not set")]

OWNER = "owner-takedown"
OPERATOR = "operator-takedown"


@pytest.fixture
def book_id():
    return f"td-{uuid.uuid4().hex[:12]}"


@pytest_asyncio.fixture
async def pool(book_id, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "artifact_store_dir", str(tmp_path))
    p = await asyncpg.create_pool(DSN, min_size=1, max_size=2)
    app.state.db = p
    async with p.acquire() as c:
        await c.execute(
            "INSERT INTO account (idp_sub, email) VALUES ($1, $2) ON CONFLICT (idp_sub) DO NOTHING",
            OWNER,
            "owner@example.org",
        )
    mail = AsyncMock(return_value=True)
    try:
        with patch.object(takedown_mail, "send_html_email", new=mail):
            yield p
    finally:
        async with p.acquire() as c:
            await c.execute("DELETE FROM commons_report WHERE book_id = $1", book_id)
            await c.execute("DELETE FROM author_commons_entry WHERE book_id = $1", book_id)
            await c.execute("DELETE FROM published_artifact WHERE book_id = $1", book_id)
            await c.execute("DELETE FROM admin_audit WHERE target_sub = $1", f"commons:{book_id}")
            await c.execute("DELETE FROM account WHERE idp_sub = $1", OWNER)
        app.state.db = None
        await p.close()


def _as(sub, *, admin=False):
    if admin:
        app.dependency_overrides[require_super_admin] = lambda: Principal(
            sub=sub, email="op@example.org", issuer="iss", is_super_admin=True
        )
    app.dependency_overrides[require_user] = lambda: Principal(
        sub=sub, email=f"{sub}@x.com", issuer="iss"
    )


@pytest.fixture(autouse=True)
def _one_reporter_flags(monkeypatch):
    # Most cases below test the flag path, not the threshold. Threshold tests override this.
    monkeypatch.setattr(settings, "commons_auto_flag_min_reporters", 1)


@pytest.fixture(autouse=True)
def _clear_overrides():
    yield
    app.dependency_overrides.pop(require_user, None)
    app.dependency_overrides.pop(require_super_admin, None)


async def _publish(pool, book_id):
    path = artifact_store.store_artifact(book_id, "epub", b"epub-bytes")
    async with pool.acquire() as c:
        await published_repo.upsert(
            c,
            book_id=book_id,
            fmt="epub",
            content_hash=artifact_store.content_hash(b"epub-bytes"),
            size_bytes=10,
            filename="book.epub",
            storage_path=path,
            published_by_sub=OWNER,
        )
        await commons_repo.upsert_publish(
            c,
            book_id=book_id,
            owner_sub=OWNER,
            title="Algebra",
            author_name="Ada",
            account_name="acme",
            description=None,
            language="en",
            cover_svg=None,
            fmt="epub",
            bump_version=True,
        )


async def _status(pool, book_id):
    async with pool.acquire() as c:
        e = await commons_repo.get_entry(c, book_id)
        return e.status if e else None


async def _report(client, book_id, reason, *, contact=None):
    _as("member-1")
    body = {"reason": reason, "description": "details here"}
    if contact:
        body["contact_email"] = contact
    return await client.post(f"/api/v1/author-commons/{book_id}/reports", json=body)


async def test_non_auto_report_keeps_book_live_and_is_queued(client, pool, book_id):
    await _publish(pool, book_id)
    resp = await _report(client, book_id, "copyright")
    assert resp.status_code == 201, resp.text
    assert await _status(pool, book_id) == "live"


async def test_report_on_missing_book_is_404(client, pool, book_id):
    resp = await _report(client, book_id, "copyright")
    assert resp.status_code == 404


async def test_auto_reason_flags_book_and_hides_it_from_members(client, pool, book_id):
    await _publish(pool, book_id)
    resp = await _report(client, book_id, "harmful_or_illegal")
    assert resp.status_code == 201
    assert await _status(pool, book_id) == "flagged"

    _as("member-1")
    assert (await client.get(f"/api/v1/author-commons/{book_id}")).status_code == 404
    assert (await client.get(f"/api/v1/library/{book_id}/artifacts/epub")).status_code == 404


async def test_owner_cannot_hide_or_republish_a_flagged_book(client, pool, book_id):
    await _publish(pool, book_id)
    await _report(client, book_id, "impersonation")
    _as(OWNER)
    hide = await client.post(f"/api/v1/library/{book_id}/hide")
    assert hide.status_code == 409
    assert await _status(pool, book_id) == "flagged"

    async with pool.acquire() as c:
        with pytest.raises(commons_repo.CommonsLocked):
            await commons_repo.upsert_publish(
                c,
                book_id=book_id,
                owner_sub=OWNER,
                title="Algebra 2",
                author_name="Ada",
                account_name="acme",
                description=None,
                language="en",
                cover_svg=None,
                fmt="epub",
                bump_version=True,
            )
    assert await _status(pool, book_id) == "flagged"


async def test_restore_brings_flagged_book_back_and_audits(client, pool, book_id):
    await _publish(pool, book_id)
    await _report(client, book_id, "harmful_or_illegal")
    _as(OPERATOR, admin=True)
    resp = await client.post(f"/api/v1/admin/commons/entries/{book_id}/restore")
    assert resp.status_code == 200, resp.text
    assert resp.json()["book_status"] == "live"
    assert await _status(pool, book_id) == "live"
    async with pool.acquire() as c:
        n = await c.fetchval(
            "SELECT count(*) FROM admin_audit WHERE action = $1 AND target_sub = $2",
            "commons.entry.restore",
            f"commons:{book_id}",
        )
    assert n == 1


async def test_restore_of_live_book_is_409(client, pool, book_id):
    await _publish(pool, book_id)
    _as(OPERATOR, admin=True)
    resp = await client.post(f"/api/v1/admin/commons/entries/{book_id}/restore")
    assert resp.status_code == 409


async def test_triage_remove_removes_book_closes_report_and_audits(client, pool, book_id):
    await _publish(pool, book_id)
    rep = await _report(client, book_id, "copyright")
    report_id = rep.json()["id"]

    _as(OPERATOR, admin=True)
    listing = await client.get("/api/v1/admin/commons/reports")
    assert listing.status_code == 200
    assert any(item["id"] == report_id for item in listing.json()["items"])

    resp = await client.post(
        f"/api/v1/admin/commons/reports/{report_id}/triage",
        json={"action": "remove", "note": "confirmed"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {
        "report_id": report_id,
        "report_status": "actioned",
        "book_id": book_id,
        "book_status": "removed",
    }
    assert await _status(pool, book_id) == "removed"

    again = await client.post(
        f"/api/v1/admin/commons/reports/{report_id}/triage", json={"action": "dismiss"}
    )
    assert again.status_code == 409


async def test_triage_dismiss_leaves_book_untouched(client, pool, book_id):
    await _publish(pool, book_id)
    report_id = (await _report(client, book_id, "other")).json()["id"]
    _as(OPERATOR, admin=True)
    resp = await client.post(
        f"/api/v1/admin/commons/reports/{report_id}/triage", json={"action": "dismiss"}
    )
    assert resp.status_code == 200
    assert resp.json()["report_status"] == "dismissed"
    assert await _status(pool, book_id) == "live"


async def test_admin_routes_require_super_admin(client, pool, book_id):
    await _publish(pool, book_id)
    _as("member-1")
    resp = await client.get("/api/v1/admin/commons/reports")
    assert resp.status_code == 403
    resp = await client.post(f"/api/v1/admin/commons/entries/{book_id}/restore")
    assert resp.status_code == 403


async def test_default_threshold_needs_distinct_accounts(client, pool, book_id, monkeypatch):
    monkeypatch.setattr(settings, "commons_auto_flag_min_reporters", 3)
    await _publish(pool, book_id)

    async def report_as(sub):
        _as(sub)
        return await client.post(
            f"/api/v1/author-commons/{book_id}/reports",
            json={"reason": "impersonation", "description": "pretends to be a teacher"},
        )

    assert (await report_as("member-1")).status_code == 201
    assert (await report_as("member-2")).status_code == 201
    assert await _status(pool, book_id) == "live"  # two accounts: not yet

    # The same account again does not count as a new reporter.
    assert (await report_as("member-2")).status_code == 201
    assert await _status(pool, book_id) == "live"

    assert (await report_as("member-3")).status_code == 201
    assert await _status(pool, book_id) == "flagged"  # third distinct account


async def test_restore_closes_old_reports_so_one_new_report_cannot_reflag(
    client, pool, book_id, monkeypatch
):
    monkeypatch.setattr(settings, "commons_auto_flag_min_reporters", 3)
    await _publish(pool, book_id)
    for sub in ("member-1", "member-2", "member-3"):
        _as(sub)
        await client.post(
            f"/api/v1/author-commons/{book_id}/reports",
            json={"reason": "impersonation", "description": "pretends to be a teacher"},
        )
    assert await _status(pool, book_id) == "flagged"

    _as(OPERATOR, admin=True)
    assert (
        await client.post(f"/api/v1/admin/commons/entries/{book_id}/restore")
    ).status_code == 200
    assert await _status(pool, book_id) == "live"

    # One new report after the restore must not re-flag: the old three are closed.
    _as("member-4")
    await client.post(
        f"/api/v1/author-commons/{book_id}/reports",
        json={"reason": "impersonation", "description": "again"},
    )
    assert await _status(pool, book_id) == "live"
    async with pool.acquire() as c:
        open_left = await c.fetchval(
            "SELECT count(*) FROM commons_report WHERE book_id=$1 AND status='open'", book_id
        )
    assert open_left == 1
