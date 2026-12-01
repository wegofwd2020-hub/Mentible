"""Legacy artifact path planner (pure: no database, no disk)."""

from __future__ import annotations

import hashlib

import pytest

from backend.config import settings
from backend.src.library import artifact_migration as am
from backend.src.library import artifact_store


def _h(b: bytes) -> str:
    return "sha256:" + hashlib.sha256(b).hexdigest()


@pytest.fixture(autouse=True)
def _store(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "artifact_store_dir", str(tmp_path))


def test_legacy_layout_really_collides():
    # The bug this migration repairs: distinct ids share one legacy folder.
    assert am.legacy_path("a.b", "epub") == am.legacy_path("a-b", "epub")
    assert artifact_store.artifact_path("a.b", "epub") != artifact_store.artifact_path(
        "a-b", "epub"
    )


def test_shared_legacy_file_moves_for_owner_and_drops_the_overwritten_row():
    shared = am.legacy_path("a.b", "epub")
    owner_bytes, other_bytes = b"owner-epub", b"other-epub"
    rows = [
        am.StoredRow("a.b", "epub", shared, _h(owner_bytes)),
        am.StoredRow("a-b", "epub", shared, _h(other_bytes)),  # overwrote the owner's file
    ]
    # The file on disk now holds the second writer's bytes.
    decisions = am.plan(rows, lambda p: other_bytes if p == shared else None)
    by_book = {d.row.book_id: d for d in decisions}
    assert by_book["a-b"].action is am.Action.MOVE  # it is the file's current content
    assert by_book["a.b"].action is am.Action.LOST  # its content is gone
    assert by_book["a-b"].new_path == artifact_store.artifact_path("a-b", "epub")


def test_owner_is_matched_when_its_bytes_are_on_disk():
    shared = am.legacy_path("a.b", "epub")
    data = b"epub"
    rows = [
        am.StoredRow("a.b", "epub", shared, _h(data)),
        am.StoredRow("a-b", "epub", shared, _h(b"x")),
    ]
    decisions = am.plan(rows, lambda p: data)
    by_book = {d.row.book_id: d.action for d in decisions}
    assert by_book == {"a.b": am.Action.MOVE, "a-b": am.Action.LOST}


def test_identical_bytes_from_two_books_both_move():
    shared = am.legacy_path("a.b", "epub")
    data = b"same"
    rows = [
        am.StoredRow("a.b", "epub", shared, _h(data)),
        am.StoredRow("a-b", "epub", shared, _h(data)),
    ]
    decisions = am.plan(rows, lambda p: data)
    assert [d.action for d in decisions] == [am.Action.MOVE, am.Action.MOVE]


def test_missing_shared_file_is_missing_not_moved():
    shared = am.legacy_path("a.b", "pdf")
    rows = [
        am.StoredRow("a.b", "pdf", shared, _h(b"p")),
        am.StoredRow("a-b", "pdf", shared, _h(b"q")),
    ]
    decisions = am.plan(rows, lambda p: None)
    assert {d.action for d in decisions} == {am.Action.MISSING}


def test_unique_legacy_and_new_layout_rows_are_left_alone():
    unique = am.legacy_path("solo", "epub")
    new = artifact_store.artifact_path("new-book", "pdf")
    rows = [
        am.StoredRow("solo", "epub", unique, _h(b"s")),
        am.StoredRow("new-book", "pdf", new, _h(b"n")),
    ]
    decisions = am.plan(rows, lambda p: b"s")
    actions = {d.row.book_id: d.action for d in decisions}
    assert actions == {"solo": am.Action.UNIQUE_LEGACY, "new-book": am.Action.ALREADY_NEW}


def test_unrecognised_path_is_reported_never_touched():
    rows = [am.StoredRow("x", "epub", "/somewhere/else.epub", _h(b"e"))]
    decisions = am.plan(rows, lambda p: b"e")
    assert decisions[0].action is am.Action.UNKNOWN_LAYOUT
    assert decisions[0].new_path is None


def test_summary_counts_every_action():
    decisions = am.plan([am.StoredRow("x", "epub", "/nope", _h(b"e"))], lambda p: None)
    counts = am.summarize(decisions)
    assert set(counts) == {a.value for a in am.Action}  # every action is reported
    assert counts["unknown_layout"] == 1 and sum(counts.values()) == 1
