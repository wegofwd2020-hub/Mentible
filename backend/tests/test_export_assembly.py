"""F4 server-side assembly: `assemble=true` compiles the book the server builds from the
project's own TOC and latest topic versions, never the client's body. Calls the real
routes; the compiler, project/topic reads and the gate are stubbed."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

from backend.src.export import compiler
from backend.src.export.compiler import ExportResult
from backend.src.trust import project_repo, topic_repo
from backend.tests.test_export_approval_recheck import DENIED, _sign_in, _sign_out
from backend.tests.test_export_async import _BOOK, _wait_for_status

PROJECT_ID = str(uuid.uuid4())
TOC = {
    "subjects": [
        {"subject_label": "Mechanics", "units": [{"id": "u1", "title": "Kinematics"}]},
    ]
}
SECTIONS = [{"heading": "Velocity", "body": "It is $v=d/t$.", "source_ids": []}]
# A tampered client body: a fake topic that is not in the project, and a rewritten unit id.
TAMPERED = {
    **_BOOK,
    "toc": {"subjects": [{"subject_label": "X", "units": [{"id": "evil", "title": "Evil"}]}]},
    "content": {"evil": {"topicId": "evil", "title": "Evil", "lesson": {"sections": []}}},
}


def _patch_project(monkeypatch, *, rights=False):
    project = SimpleNamespace(
        id=PROJECT_ID,
        title="Physics & Friends",
        toc=TOC,
        rights_attested_at=datetime(2026, 3, 1, tzinfo=UTC) if rights else None,
        rights_holder="Test Holder" if rights else None,
    )
    version = SimpleNamespace(
        id=uuid.uuid4(), topic_id="u1", version_no=1, content={"sections": SECTIONS}
    )

    async def _get(conn, *, project_id):
        return project

    async def _inputs(conn, *, project_id):
        return []

    async def _versions(conn, *, project_id):
        return [version]

    monkeypatch.setattr(project_repo, "get_project", _get)
    monkeypatch.setattr(project_repo, "list_inputs", _inputs)
    monkeypatch.setattr(topic_repo, "list_topic_versions", _versions)


def _capture_compile(monkeypatch, store: dict):
    async def fake(raw: bytes, *, fmt="epub", diagrams=False, profile="default"):
        store["book"] = json.loads(raw)
        return ExportResult(data=b"PK-epub", title="Physics & Friends", warnings=[])

    monkeypatch.setattr(compiler, "compile_book", fake)


async def test_sync_export_compiles_server_assembled_book_not_client_body(client, monkeypatch):
    _sign_in(monkeypatch, gate_results=[None])
    _patch_project(monkeypatch)
    seen: dict = {}
    _capture_compile(monkeypatch, seen)
    try:
        resp = await client.post(
            f"/api/v1/export?format=epub&assemble=true&project_id={PROJECT_ID}",
            content=json.dumps(TAMPERED),
        )
    finally:
        _sign_out()
    assert resp.status_code == 200
    book = seen["book"]
    assert [u["id"] for s in book["toc"]["subjects"] for u in s["units"]] == ["u1"]
    assert "evil" not in book["content"]
    assert book["content"]["u1"]["lesson"]["sections"][0]["body_markdown"] == "It is $v=d/t$."


async def test_async_export_compiles_server_assembled_book(client, monkeypatch, fake_redis):
    _sign_in(monkeypatch, gate_results=[None, None])
    _patch_project(monkeypatch)
    seen: dict = {}
    _capture_compile(monkeypatch, seen)
    try:
        submit = await client.post(
            f"/api/v1/export/jobs?format=epub&assemble=true&project_id={PROJECT_ID}",
            content=json.dumps(TAMPERED),
        )
        body = await _wait_for_status(client, submit.json()["job_id"])
    finally:
        _sign_out()
    assert body["status"] == "done"
    assert "evil" not in seen["book"]["content"]
    assert [u["id"] for s in seen["book"]["toc"]["subjects"] for u in s["units"]] == ["u1"]


async def test_assembled_book_still_subject_to_the_gate(client, monkeypatch):
    _sign_in(monkeypatch, gate_results=[DENIED])
    _patch_project(monkeypatch)
    seen: dict = {}
    _capture_compile(monkeypatch, seen)
    try:
        resp = await client.post(
            f"/api/v1/export?format=epub&assemble=true&project_id={PROJECT_ID}",
            content=json.dumps(TAMPERED),
        )
    finally:
        _sign_out()
    assert resp.status_code == 409
    assert "book" not in seen  # never compiled


async def test_assemble_requires_sign_in(client, monkeypatch):
    _patch_project(monkeypatch)
    resp = await client.post(
        f"/api/v1/export?format=epub&assemble=true&project_id={PROJECT_ID}",
        content=json.dumps(TAMPERED),
    )
    assert resp.status_code == 401


async def test_assemble_requires_project_id(client, monkeypatch):
    _sign_in(monkeypatch, gate_results=[None])
    try:
        resp = await client.post(
            "/api/v1/export?format=epub&assemble=true", content=json.dumps(_BOOK)
        )
    finally:
        _sign_out()
    assert resp.status_code == 422


async def test_rights_line_comes_from_project_not_client(client, monkeypatch):
    _sign_in(monkeypatch, gate_results=[None])
    _patch_project(monkeypatch, rights=True)
    seen: dict = {}
    _capture_compile(monkeypatch, seen)
    try:
        await client.post(
            f"/api/v1/export?format=epub&assemble=true&project_id={PROJECT_ID}",
            content=json.dumps(TAMPERED),
        )
    finally:
        _sign_out()
    assert seen["book"]["metadata"] == {"rights": "© 2026 Test Holder. All rights reserved."}


async def test_assembled_book_over_size_cap_is_rejected(client, monkeypatch):
    import backend.src.export.router as export_router_mod

    _sign_in(monkeypatch, gate_results=[None])
    _patch_project(monkeypatch)
    monkeypatch.setattr(export_router_mod, "_MAX_BODY_BYTES", 200)
    seen: dict = {}
    _capture_compile(monkeypatch, seen)
    try:
        resp = await client.post(
            f"/api/v1/export?format=epub&assemble=true&project_id={PROJECT_ID}",
            content=json.dumps(TAMPERED),
        )
    finally:
        _sign_out()
    assert resp.status_code == 413
    assert "book" not in seen
