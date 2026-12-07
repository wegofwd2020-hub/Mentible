"""F4 endpoint tests: approval is enforced on export, and re-checked after the compile.

Calls the real routes (POST /export, POST /export/jobs). The compiler is mocked, the
publish gate is driven by a scripted sequence (allowed at submit, denied after the
compile), and the Free/Pro feature check is stubbed. Nothing is stored or published
when the re-check denies.
"""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace

from backend.main import app
from backend.src.auth.deps import optional_user
from backend.src.auth.principal import Principal
from backend.src.export import compiler
from backend.src.export import router as export_router
from backend.src.export import tasks as export_tasks
from backend.src.trust import publish_gate
from backend.tests.test_export_async import _BOOK, _fake_compile, _wait_for_status
from backend.tests.test_library import _Pool, _RecordingConn

PROJECT_ID = str(uuid.uuid4())
DENIED = (409, {"detail": "Not approved", "unapproved_topic_ids": ["u1"]})


def _sign_in(monkeypatch, *, gate_results):
    """Signed-in caller. `gate_results` is the sequence of publish-gate answers."""
    app.dependency_overrides[optional_user] = lambda: Principal(
        sub="author-1", email="a@x.com", issuer="iss"
    )
    calls: list[dict] = []

    async def _check(pool, **kwargs):
        calls.append(kwargs)
        return gate_results[min(len(calls) - 1, len(gate_results) - 1)]

    async def _acct(conn, **kwargs):
        return SimpleNamespace(id=uuid.uuid4())

    async def _has(conn, **kwargs):
        return True

    monkeypatch.setattr(publish_gate, "check_publish", _check)
    monkeypatch.setattr(export_router.accounts_repo, "get_or_create_account", _acct)
    monkeypatch.setattr(export_router, "has_feature", _has)
    app.state.db = _Pool(_RecordingConn())
    return calls


def _sign_out():
    app.dependency_overrides.pop(optional_user, None)
    app.state.db = None


async def test_sync_export_denied_after_compile_returns_409_and_no_bytes(client, monkeypatch):
    calls = _sign_in(monkeypatch, gate_results=[None, DENIED])
    rec: dict = {}
    monkeypatch.setattr(compiler, "compile_book", _fake_compile(rec, data=b"PK-epub"))
    try:
        resp = await client.post(
            f"/api/v1/export?format=epub&project_id={PROJECT_ID}", content=json.dumps(_BOOK)
        )
    finally:
        _sign_out()
    assert rec == {"fmt": "epub", "diagrams": False}  # the compile did run
    assert len(calls) == 2  # gate at request, re-check after compile
    assert resp.status_code == 409
    assert resp.json()["unapproved_topic_ids"] == ["u1"]
    assert b"PK-epub" not in resp.content


async def test_async_export_withdrawn_mid_compile_stores_and_publishes_nothing(
    client, monkeypatch, fake_redis
):
    calls = _sign_in(monkeypatch, gate_results=[None, DENIED])
    rec: dict = {}
    monkeypatch.setattr(compiler, "compile_book", _fake_compile(rec, data=b"PK-epub"))
    try:
        submit = await client.post(
            f"/api/v1/export/jobs?format=epub&project_id={PROJECT_ID}", content=json.dumps(_BOOK)
        )
        assert submit.status_code == 202
        job_id = submit.json()["job_id"]
        body = await _wait_for_status(client, job_id)
    finally:
        _sign_out()
    assert len(calls) == 2
    assert body["status"] == "failed"
    assert "withdrawn" in body["error"]
    assert body.get("filename") is None and body.get("size") is None
    assert await fake_redis.get(export_tasks.export_artifact_key(uuid.UUID(job_id))) is None


async def test_async_export_still_done_when_approval_holds(client, monkeypatch, fake_redis):
    calls = _sign_in(monkeypatch, gate_results=[None, None])
    rec: dict = {}
    monkeypatch.setattr(compiler, "compile_book", _fake_compile(rec, data=b"PK-epub"))
    try:
        submit = await client.post(
            f"/api/v1/export/jobs?format=epub&project_id={PROJECT_ID}", content=json.dumps(_BOOK)
        )
        body = await _wait_for_status(client, submit.json()["job_id"])
    finally:
        _sign_out()
    assert len(calls) == 2
    assert body["status"] == "done"
