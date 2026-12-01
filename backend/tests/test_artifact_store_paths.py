"""Artifact storage paths must be injective: distinct book ids never share a file."""

from __future__ import annotations

from backend.config import settings
from backend.src.library import artifact_store


def test_ids_that_sanitize_to_the_same_name_get_different_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "artifact_store_dir", str(tmp_path))
    paths = {artifact_store.artifact_path(b, "epub") for b in ("a.b", "a-b", "a b", "a/b", "a_b")}
    assert len(paths) == 5


def test_path_stays_inside_store_for_hostile_ids(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "artifact_store_dir", str(tmp_path))
    p = artifact_store.artifact_path("../../etc/passwd", "pdf")
    artifact_store._assert_within_store(p)  # must not raise
    assert p.endswith("pdf.pdf")
