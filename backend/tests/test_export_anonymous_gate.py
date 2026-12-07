"""F4 item 2: anonymous callers cannot export a book. The cover thumbnail stays open."""

from __future__ import annotations

import json

from backend.tests.test_export_async import _BOOK


async def test_anonymous_sync_export_is_401(client):
    resp = await client.post("/api/v1/export?format=epub", content=json.dumps(_BOOK))
    assert resp.status_code == 401
    assert resp.json() == {"detail": "sign in"}


async def test_anonymous_async_export_is_401(client):
    resp = await client.post("/api/v1/export/jobs?format=pdf", content=json.dumps(_BOOK))
    assert resp.status_code == 401
    assert resp.json() == {"detail": "sign in"}


async def test_anonymous_docx_and_pack_are_401(client):
    for fmt in ("docx", "pack"):
        resp = await client.post(f"/api/v1/export?format={fmt}", content=json.dumps(_BOOK))
        assert resp.status_code == 401, fmt


async def test_anonymous_cover_is_not_gated(client):
    resp = await client.post("/api/v1/export?format=cover", content=json.dumps(_BOOK))
    assert resp.status_code != 401
