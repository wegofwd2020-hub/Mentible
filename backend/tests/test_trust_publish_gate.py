"""F4 regression tests: a trust-project book reaches export / Author Commons only
when every TOC topic with content has an approved latest version, and a
social derivative is cut only from an approved topic version.

Repos are monkeypatched (no DB), so these run in CI. The pre-fix code had no
gate: the route tests below fail there (they expect 409 / no claim write).
"""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace

import pytest

from backend.main import app
from backend.src.auth.deps import require_user
from backend.src.auth.principal import Principal
from backend.src.library import published_repo
from backend.src.library import router as library_router
from backend.src.trust import publish_gate
from backend.src.trust.publish_gate import (
    PublishNotApproved,
    TopicVersionNotApproved,
    latest_by_topic,
    toc_topic_ids,
)
from backend.tests.test_library import _Pool, _RecordingConn

PROJECT_ID = str(uuid.uuid4())
TOC = {
    "subjects": [
        {
            "subject_label": "M",
            "units": [{"id": "t1", "title": "One"}, {"id": "t2", "title": "Two"}],
        },
    ]
}


def _tv(tv_id, topic_id, version_no):
    return SimpleNamespace(id=tv_id, topic_id=topic_id, version_no=version_no)


class _Approvals:
    """Stands in for topic_approval_repo.is_topic_validated: set of approved version ids."""

    def __init__(self, approved):
        self.approved = set(approved)

    async def __call__(self, conn, *, topic_version_id):
        return topic_version_id in self.approved


def _patch_project(monkeypatch, *, versions, approved, toc=TOC):
    async def _ok_access(conn, *, account_id, project_id):
        return "owner"

    async def _get_project(conn, *, project_id):
        return SimpleNamespace(toc=toc)

    async def _list_versions(conn, *, project_id):
        return versions

    monkeypatch.setattr(publish_gate, "require_project_access", _ok_access)
    monkeypatch.setattr(publish_gate.project_repo, "get_project", _get_project)
    monkeypatch.setattr(publish_gate.topic_repo, "list_topic_versions", _list_versions)
    monkeypatch.setattr(
        publish_gate.topic_approval_repo, "is_topic_validated", _Approvals(approved)
    )


# ── pure helpers ────────────────────────────────────────────────────────────
def test_toc_topic_ids_in_toc_order():
    assert toc_topic_ids(TOC) == ["t1", "t2"]
    assert toc_topic_ids(None) == []


def test_latest_by_topic_picks_highest_version_no():
    a, b = uuid.uuid4(), uuid.uuid4()
    latest = latest_by_topic([_tv(a, "t1", 1), _tv(b, "t1", 2)])
    assert latest["t1"].id == b


# ── gate decision ──────────────────────────────────────────────────────────
async def test_all_latest_approved_passes(monkeypatch):
    v1, v2 = uuid.uuid4(), uuid.uuid4()
    _patch_project(monkeypatch, versions=[_tv(v1, "t1", 1), _tv(v2, "t2", 1)], approved={v1, v2})
    await publish_gate.assert_project_publishable(
        None, account_id=uuid.uuid4(), project_id=PROJECT_ID
    )


async def test_unapproved_latest_blocks_and_names_topic(monkeypatch):
    ok, bad = uuid.uuid4(), uuid.uuid4()
    _patch_project(monkeypatch, versions=[_tv(ok, "t1", 1), _tv(bad, "t2", 1)], approved={ok})
    with pytest.raises(PublishNotApproved) as exc:
        await publish_gate.assert_project_publishable(
            None, account_id=uuid.uuid4(), project_id=PROJECT_ID
        )
    assert exc.value.unapproved_topic_ids == ["t2"]


async def test_approved_older_version_does_not_cover_newer_unapproved(monkeypatch):
    old, new = uuid.uuid4(), uuid.uuid4()
    _patch_project(
        monkeypatch,
        versions=[_tv(old, "t1", 1), _tv(new, "t1", 2)],
        approved={old},  # v1 approved, v2 (latest) is not
    )
    with pytest.raises(PublishNotApproved):
        await publish_gate.assert_project_publishable(
            None, account_id=uuid.uuid4(), project_id=PROJECT_ID
        )


async def test_topic_without_versions_is_skipped(monkeypatch):
    v1 = uuid.uuid4()
    _patch_project(monkeypatch, versions=[_tv(v1, "t1", 1)], approved={v1})  # t2 never generated
    await publish_gate.assert_project_publishable(
        None, account_id=uuid.uuid4(), project_id=PROJECT_ID
    )


async def test_orphan_version_outside_toc_is_ignored(monkeypatch):
    v1, orphan = uuid.uuid4(), uuid.uuid4()
    _patch_project(
        monkeypatch,
        versions=[_tv(v1, "t1", 1), _tv(orphan, "removed-topic", 1)],
        approved={v1},  # orphan unapproved but not in TOC
    )
    await publish_gate.assert_project_publishable(
        None, account_id=uuid.uuid4(), project_id=PROJECT_ID
    )


async def test_topic_version_gate(monkeypatch):
    ok, bad = uuid.uuid4(), uuid.uuid4()
    monkeypatch.setattr(publish_gate.topic_approval_repo, "is_topic_validated", _Approvals({ok}))
    await publish_gate.assert_topic_version_approved(None, topic_version_id=ok)
    with pytest.raises(TopicVersionNotApproved):
        await publish_gate.assert_topic_version_approved(None, topic_version_id=bad)


# ── Author Commons publish: gate runs before any write ─────────────────────
_BOOK = {
    "id": "book-1",
    "title": "Physics",
    "metadata": {"author": "A. Author"},
    "toc": {"subjects": [{"subject_label": "M", "units": [{"id": "u1", "title": "K"}]}]},
    "content": {},
}


@pytest.fixture
def as_author():
    from backend.src.accounts.deps import require_active_user

    principal = Principal(sub="author-1", email="a@x.com", issuer="iss")
    app.dependency_overrides[require_user] = lambda: principal
    app.dependency_overrides[require_active_user] = lambda: principal
    yield
    app.dependency_overrides.pop(require_user, None)
    app.dependency_overrides.pop(require_active_user, None)


async def test_library_publish_unapproved_returns_409_and_writes_nothing(
    client, monkeypatch, as_author
):
    async def _acme(*a, **k):  # skip the account-name DB read (not under test)
        return "Acme"

    monkeypatch.setattr(library_router, "_publish_account_name", _acme)

    async def _blocked(pool, **k):
        return 409, {"detail": "Not approved", "unapproved_topic_ids": ["t2"]}

    async def _must_not_claim(*a, **k):  # ownership claim writes a row: must not run
        raise AssertionError("ownership claim ran before the approval gate")

    monkeypatch.setattr(publish_gate, "check_publish", _blocked)
    monkeypatch.setattr(published_repo, "claim_or_check_owner", _must_not_claim)
    app.state.db = _Pool(_RecordingConn())
    try:
        resp = await client.post(
            f"/api/v1/library/book-1/publish?format=epub&project_id={PROJECT_ID}",
            content=json.dumps(_BOOK),
        )
    finally:
        app.state.db = None
    assert resp.status_code == 409
    assert resp.json()["unapproved_topic_ids"] == ["t2"]


async def test_library_publish_without_project_id_still_gated_by_topic_overlap(
    client, monkeypatch, as_author
):
    """The F4 finding: omitting project_id must not skip the gate. The book's own
    topic ids are matched against the caller's projects server-side."""
    seen = []

    async def _spy(pool, **k):
        seen.append(k)
        return 409, {"detail": "Not approved", "unapproved_topic_ids": ["u1"]}

    async def _must_not_claim(*a, **k):
        raise AssertionError("ownership claim ran before the approval gate")

    async def _acme(*a, **k):
        return "Acme"

    monkeypatch.setattr(publish_gate, "check_publish", _spy)
    monkeypatch.setattr(library_router, "_publish_account_name", _acme)
    monkeypatch.setattr(published_repo, "claim_or_check_owner", _must_not_claim)
    app.state.db = _Pool(_RecordingConn())
    try:
        resp = await client.post(
            "/api/v1/library/book-1/publish?format=epub", content=json.dumps(_BOOK)
        )
    finally:
        app.state.db = None
    assert resp.status_code == 409
    assert seen[0]["project_id"] is None
    assert seen[0]["topic_ids"] == {"u1"}


def test_book_topic_ids_reads_toc_units():
    assert publish_gate.book_topic_ids(_BOOK) == {"u1"}
    assert publish_gate.book_topic_ids({}) == set()


async def test_assert_book_publishable_enforces_owned_overlapping_project(monkeypatch):
    unapproved = uuid.uuid4()
    owned = SimpleNamespace(id=uuid.uuid4(), toc={"subjects": [{"units": [{"id": "t2"}]}]})
    other = SimpleNamespace(id=uuid.uuid4(), toc={"subjects": [{"units": [{"id": "zz"}]}]})

    async def _list(conn, *, owner_account_id):
        return [owned, other]

    _patch_project(monkeypatch, versions=[_tv(unapproved, "t2", 1)], approved=set(), toc=owned.toc)
    monkeypatch.setattr(publish_gate.project_repo, "list_projects", _list)

    async def _none(conn, *, account_id):
        return []

    monkeypatch.setattr(publish_gate.project_repo, "list_member_projects", _none)
    with pytest.raises(PublishNotApproved):
        await publish_gate.assert_book_publishable(None, account_id=uuid.uuid4(), topic_ids={"t2"})
    # No overlap with any owned project: not gated.
    await publish_gate.assert_book_publishable(None, account_id=uuid.uuid4(), topic_ids={"nope"})


async def test_assert_book_publishable_enforces_member_project(monkeypatch):
    """A reviewer's member project counts too: access-based, not ownership-only."""
    unapproved = uuid.uuid4()
    member_proj = SimpleNamespace(id=uuid.uuid4(), toc={"subjects": [{"units": [{"id": "m1"}]}]})

    async def _owned(conn, *, owner_account_id):
        return []

    async def _member(conn, *, account_id):
        return [member_proj]

    monkeypatch.setattr(publish_gate.project_repo, "list_projects", _owned)
    monkeypatch.setattr(publish_gate.project_repo, "list_member_projects", _member)
    _patch_project(
        monkeypatch, versions=[_tv(unapproved, "m1", 1)], approved=set(), toc=member_proj.toc
    )
    monkeypatch.setattr(publish_gate.project_repo, "list_projects", _owned)
    monkeypatch.setattr(publish_gate.project_repo, "list_member_projects", _member)
    with pytest.raises(PublishNotApproved):
        await publish_gate.assert_book_publishable(None, account_id=uuid.uuid4(), topic_ids={"m1"})
