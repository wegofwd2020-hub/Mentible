"""Durable on-disk store for PUBLISHED Open-Library artifacts (ADR-027).

Distinct from the ephemeral Redis export cache: these files persist so a reader
can download a published book any time. One file per (book, format) under
`settings.artifact_store_dir/<book_id>/<format>.<ext>`. In prod the dir must be a
mounted volume, or a redeploy orphans the registry rows.
"""

from __future__ import annotations

import hashlib
import os
import re

from backend.config import settings
from backend.src.core.log_redaction import get_logger

log = get_logger(__name__)

_EXT = {"epub": "epub", "pdf": "pdf"}


def content_hash(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _safe(component: str) -> str:
    # book ids are uuids/slugs, but NEVER trust them into a path. `.` is excluded
    # from the allowlist so a `.`/`..` component can't become a directory
    # traversal; a dot-only or empty result collapses to "book".
    s = re.sub(r"[^a-zA-Z0-9_-]+", "-", component)[:120]
    return "book" if not s or set(s) <= {"-"} else s


def artifact_path(book_id: str, fmt: str) -> str:
    """Storage path for a book's artifact. The folder is a hash of the exact book id, so
    two different ids can never share a file. (`_safe` collapsed `a.b` and `a-b` to one
    folder, which let one account overwrite or delete another's file.) Existing rows keep
    their stored `storage_path`; only new publishes use this layout."""
    ext = _EXT.get(fmt, "bin")
    folder = hashlib.sha256(book_id.encode("utf-8")).hexdigest()[:32]
    return os.path.join(settings.artifact_store_dir, folder, f"{fmt}.{ext}")


def _assert_within_store(path: str) -> None:
    """Defence in depth: the resolved path must stay under the store dir."""
    root = os.path.realpath(settings.artifact_store_dir)
    resolved = os.path.realpath(path)
    if os.path.commonpath([resolved, root]) != root:
        raise ValueError("artifact path escapes the store directory")


def store_artifact(book_id: str, fmt: str, data: bytes) -> str:
    """Write the artifact to disk (replacing any prior one) and return its path."""
    path = artifact_path(book_id, fmt)
    _assert_within_store(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # Write to a temp file then rename, so a reader never sees a half-written file.
    tmp = f"{path}.tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)
    return path


def delete_artifacts(paths: list[str]) -> None:
    """Remove stored artifact files. Best effort: a missing file is fine, and a path
    outside the store is refused and skipped (never deleted)."""
    for path in paths:
        try:
            _assert_within_store(path)
            os.remove(path)
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            log.warning("artifact_delete_failed")


def read_artifact(path: str) -> bytes | None:
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None
