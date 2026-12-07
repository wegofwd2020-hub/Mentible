"""F4 publish gate (server-side approval enforcement).

A trust-project book may leave the system (export, Author Commons publish) or a
trust topic version may feed a social derivative only when its content is
approved. The mobile UI already hides unapproved content; this module is the
enforcement the server applies regardless of client.

Rule: for every topic in the project's TOC that has any version, the LATEST
version must have an `approve` as its latest topic approval. Topics with no
version contribute no content and are skipped. Same "latest" semantics as the
topic-status endpoint (trust/router.py `_topic_statuses`).

Pure data-access + decision logic. Routers translate the exceptions to HTTP.
"""

from __future__ import annotations

import uuid

from backend.src.accounts import repo as accounts_repo

from . import project_repo, topic_approval_repo, topic_repo
from .access import ProjectAccessError, require_project_access


class PublishNotApproved(Exception):
    """One or more TOC topics that would ship have an unapproved latest version."""

    def __init__(self, unapproved_topic_ids: list[str]) -> None:
        self.unapproved_topic_ids = unapproved_topic_ids
        super().__init__("unapproved topics: " + ", ".join(unapproved_topic_ids))


class TopicVersionNotApproved(Exception):
    """A single topic version is not currently approved (derivatives path)."""


def toc_topic_ids(toc: dict | None) -> list[str]:
    """Topic ids in TOC order. Mirrors what the mobile client assembles into a book."""
    ids: list[str] = []
    for subject in (toc or {}).get("subjects") or []:
        for unit in subject.get("units") or []:
            unit_id = unit.get("id")
            if unit_id:
                ids.append(unit_id)
    return ids


def latest_by_topic(versions) -> dict:
    """Latest (max version_no) TopicVersion per topic_id."""
    latest: dict = {}
    for v in versions:
        current = latest.get(v.topic_id)
        if current is None or v.version_no > current.version_no:
            latest[v.topic_id] = v
    return latest


async def assert_project_publishable(conn, *, account_id, project_id) -> None:
    """Raise ProjectAccessError (no access) or PublishNotApproved (unapproved content).

    Access is checked first so a non-member learns nothing about approval state.
    """
    pid = uuid.UUID(str(project_id))
    await require_project_access(conn, account_id=account_id, project_id=pid)
    project = await project_repo.get_project(conn, project_id=pid)
    if project is None:  # pragma: no cover - access check already proved existence
        raise ProjectAccessError(str(project_id))

    latest = latest_by_topic(await topic_repo.list_topic_versions(conn, project_id=project_id))
    unapproved: list[str] = []
    for topic_id in toc_topic_ids(project.toc):
        version = latest.get(topic_id)
        if version is None:
            continue
        if not await topic_approval_repo.is_topic_validated(conn, topic_version_id=version.id):
            unapproved.append(topic_id)
    if unapproved:
        raise PublishNotApproved(unapproved)


async def assert_topic_version_approved(conn, *, topic_version_id) -> None:
    """Raise TopicVersionNotApproved unless this exact version's latest approval is `approve`."""
    if not await topic_approval_repo.is_topic_validated(conn, topic_version_id=topic_version_id):
        raise TopicVersionNotApproved(str(topic_version_id))


def not_approved_body(exc: PublishNotApproved) -> dict:
    """JSON body for a 409 response. Stable shape for the client to render."""
    return {
        "detail": "Not approved: sign off every topic before publishing.",
        "unapproved_topic_ids": exc.unapproved_topic_ids,
    }


def book_topic_ids(book: dict) -> set[str]:
    """Topic (unit) ids in a book payload's TOC. Derived server-side from the body,
    so it does not depend on any client flag."""
    ids: set[str] = set()
    for subject in (book.get("toc") or {}).get("subjects") or []:
        for unit in subject.get("units") or []:
            if isinstance(unit, dict) and unit.get("id"):
                ids.add(str(unit["id"]))
    return ids


async def assert_book_publishable(conn, *, account_id, topic_ids: set[str]) -> None:
    """Enforce approval for every project the caller OWNS whose TOC shares a topic id
    with the book. Needs no client flag: provenance comes from the book's own topic ids.

    Residual: a caller who rewrites unit ids (in the TOC and the content map) evades the
    overlap match. Closing that needs server-side book assembly from approved versions.
    """
    if not topic_ids:
        return
    # Owned projects only. Member projects are enforced via an explicit project_id
    # (check_publish). Overlap across memberships would let a reviewer's unapproved
    # project block a member's unrelated publish.
    owned = await project_repo.list_projects(conn, owner_account_id=account_id)
    for project in owned:
        if topic_ids & set(toc_topic_ids(project.toc)):
            await assert_project_publishable(conn, account_id=account_id, project_id=project.id)


async def check_publish(
    pool, *, sub: str, email: str | None, topic_ids: set[str], project_id=None
) -> tuple[int, dict] | None:
    """Router helper. Returns (http_status, body) to reject, or None to allow.

    Always runs the owner-overlap check. An explicit `project_id` additionally
    enforces that project, and fails closed on access.
    Creates the account row if absent (authed endpoints use get_or_create_account).
    """
    async with pool.acquire() as conn:
        account = await accounts_repo.get_or_create_account(conn, idp_sub=sub, email=email)
        try:
            if project_id is not None:
                await assert_project_publishable(conn, account_id=account.id, project_id=project_id)
            await assert_book_publishable(conn, account_id=account.id, topic_ids=topic_ids)
        except ProjectAccessError:
            return 403, {"detail": "no access to this project"}
        except PublishNotApproved as exc:
            return 409, not_approved_body(exc)
    return None
