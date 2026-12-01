"""Author Commons takedown: state transitions and member reports (spec §3–§6).

Pure policy lives here (`next_status`, `AUTO_FLAG_REASONS`) so it can be tested without a
database. The database functions take the row lock (`SELECT ... FOR UPDATE`) inside a
transaction, so two operators acting at once cannot both win a transition.

Book states (`author_commons_entry.status`):
- live     → visible to members
- hidden   → owner took it down; visible to nobody; owner may republish
- flagged  → operator took it down pending review; owner may NOT republish
- removed  → operator removed it; owner may NOT republish

Only `flag`, `restore` and `remove` change a book's state. Triage of a report on its own
(`dismiss`) does not touch the book.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

import asyncpg

from backend.config import settings

REPORT_REASONS: tuple[str, ...] = (
    "copyright",
    "defamation_or_harassment",
    "harmful_or_illegal",
    "impersonation",
    "other",
)

# Reasons that hide the listing as soon as the report is filed (spec §5.1). Proposed
# defaults, pending owner decision #2.
AUTO_FLAG_REASONS: frozenset[str] = frozenset({"harmful_or_illegal", "impersonation"})


def should_auto_flag(distinct_reporters: int, threshold: int) -> bool:
    """True once enough different accounts have reported the listing for a serious reason."""
    return distinct_reporters >= max(1, threshold)


# Book-state actions an operator may take.
BOOK_ACTIONS: frozenset[str] = frozenset({"flag", "restore", "remove"})
# Report triage actions. `flag` and `remove` also act on the book; `dismiss` does not.
TRIAGE_ACTIONS: frozenset[str] = frozenset({"dismiss", "flag", "remove"})

_LOCKED_STATES = frozenset({"flagged", "removed"})


class TransitionError(Exception):
    """The requested action is not allowed from the book's current state."""

    def __init__(self, current: str, action: str) -> None:
        super().__init__(f"cannot {action} a book that is {current}")
        self.current = current
        self.action = action


class BookNotFound(Exception):
    pass


def is_locked(status: str) -> bool:
    """True when the owner may not republish or hide the book (operator-controlled)."""
    return status in _LOCKED_STATES


def next_status(current: str, action: str) -> str:
    """The only legal book-state moves. Raises TransitionError otherwise."""
    if action == "flag" and current == "live":
        return "flagged"
    if action == "restore" and current == "flagged":
        return "live"
    if action == "remove" and current in ("live", "hidden", "flagged"):
        return "removed"
    raise TransitionError(current, action)


@dataclass(frozen=True)
class BookChange:
    book_id: str
    previous: str
    current: str
    owner_sub: str
    title: str


async def apply_book_action(
    conn: asyncpg.Connection,
    *,
    book_id: str,
    action: str,
    flag_reason: str | None = None,
) -> BookChange:
    """Apply one operator action to a listing, atomically. Raises BookNotFound or
    TransitionError. The caller records the audit row and sends notifications."""
    async with conn.transaction():
        row = await conn.fetchrow(
            "SELECT book_id, status, owner_sub, title FROM author_commons_entry "
            "WHERE book_id = $1 FOR UPDATE",
            book_id,
        )
        if row is None:
            raise BookNotFound(book_id)
        previous = row["status"]
        current = next_status(previous, action)
        if current == "flagged":
            await conn.execute(
                "UPDATE author_commons_entry SET status = $2, flag_reason = $3, "
                "flagged_at = now(), updated_at = now() WHERE book_id = $1",
                book_id,
                current,
                flag_reason,
            )
        elif current == "live":
            await conn.execute(
                "UPDATE author_commons_entry SET status = $2, flag_reason = NULL, "
                "flagged_at = NULL, updated_at = now() WHERE book_id = $1",
                book_id,
                current,
            )
        else:
            await conn.execute(
                "UPDATE author_commons_entry SET status = $2, updated_at = now() "
                "WHERE book_id = $1",
                book_id,
                current,
            )
    return BookChange(
        book_id=book_id,
        previous=previous,
        current=current,
        owner_sub=row["owner_sub"],
        title=row["title"],
    )


@dataclass(frozen=True)
class Report:
    id: uuid.UUID
    book_id: str
    reason: str
    description: str
    contact_email: str | None
    status: str
    triage_note: str | None
    triaged_by_sub: str | None
    triaged_at: datetime | None
    created_at: datetime


def _report_row(r: asyncpg.Record) -> Report:
    return Report(
        id=r["id"],
        book_id=r["book_id"],
        reason=r["reason"],
        description=r["description"],
        contact_email=r["contact_email"],
        status=r["status"],
        triage_note=r["triage_note"],
        triaged_by_sub=r["triaged_by_sub"],
        triaged_at=r["triaged_at"],
        created_at=r["created_at"],
    )


async def file_report(
    conn: asyncpg.Connection,
    *,
    book_id: str,
    reporter_account_id: uuid.UUID | None,
    reason: str,
    description: str,
    contact_email: str | None,
) -> tuple[Report, BookChange | None]:
    """File a report on a live listing. For auto-flag reasons the listing is flagged in the
    same transaction once `commons_auto_flag_min_reporters` distinct accounts have reported it.
    Raises BookNotFound when the listing is missing or not live."""
    threshold = settings.commons_auto_flag_min_reporters
    async with conn.transaction():
        status = await conn.fetchval(
            "SELECT status FROM author_commons_entry WHERE book_id = $1 FOR UPDATE", book_id
        )
        if status is None or status not in ("live", "flagged"):
            # Hidden, removed and unknown books are not reportable.
            raise BookNotFound(book_id)
        r = await conn.fetchrow(
            """
            INSERT INTO commons_report
                (book_id, reporter_account_id, reason, description, contact_email)
            VALUES ($1, $2, $3, $4, $5)
            RETURNING *
            """,
            book_id,
            reporter_account_id,
            reason,
            description,
            contact_email,
        )
        report = _report_row(r)
        change = None
        if reason in AUTO_FLAG_REASONS and status == "live":
            # Count distinct accounts, not reports: one account filing twice is one reporter.
            reporters = await conn.fetchval(
                "SELECT count(DISTINCT reporter_account_id) FROM commons_report "
                "WHERE book_id = $1 AND status = 'open' AND reason = ANY($2::text[]) "
                "AND reporter_account_id IS NOT NULL",
                book_id,
                sorted(AUTO_FLAG_REASONS),
            )
            if should_auto_flag(reporters, threshold):
                change = await apply_book_action(
                    conn, book_id=book_id, action="flag", flag_reason=reason
                )
    return report, change


async def list_reports(
    conn: asyncpg.Connection, *, status: str, limit: int, offset: int
) -> tuple[list[tuple[Report, str | None, str | None]], int]:
    """Reports newest first, each with the listing's title and current status."""
    total = await conn.fetchval("SELECT count(*) FROM commons_report WHERE status = $1", status)
    rows = await conn.fetch(
        """
        SELECT r.*, e.title, e.status AS book_status
        FROM commons_report r
        LEFT JOIN author_commons_entry e ON e.book_id = r.book_id
        WHERE r.status = $1
        ORDER BY r.created_at DESC, r.id
        LIMIT $2 OFFSET $3
        """,
        status,
        limit,
        offset,
    )
    return [(_report_row(r), r["title"], r["book_status"]) for r in rows], total


async def get_report(conn: asyncpg.Connection, report_id: uuid.UUID) -> Report | None:
    r = await conn.fetchrow("SELECT * FROM commons_report WHERE id = $1", report_id)
    return _report_row(r) if r else None


async def close_report(
    conn: asyncpg.Connection,
    *,
    report_id: uuid.UUID,
    status: str,
    note: str | None,
    triaged_by_sub: str,
) -> Report | None:
    """Close an open report. Returns None if it is missing or already closed."""
    r = await conn.fetchrow(
        """
        UPDATE commons_report
        SET status = $2, triage_note = $3, triaged_by_sub = $4, triaged_at = now()
        WHERE id = $1 AND status = 'open'
        RETURNING *
        """,
        report_id,
        status,
        note,
        triaged_by_sub,
    )
    return _report_row(r) if r else None


async def close_open_reports_for_book(
    conn: asyncpg.Connection, *, book_id: str, note: str, triaged_by_sub: str
) -> int:
    """Close every open report on a book. Used on restore: the operator has reviewed the
    listing, so earlier reports must not count toward a new auto-flag. Returns the count."""
    rows = await conn.fetch(
        """
        UPDATE commons_report
        SET status = 'dismissed', triage_note = $2, triaged_by_sub = $3, triaged_at = now()
        WHERE book_id = $1 AND status = 'open'
        RETURNING id
        """,
        book_id,
        note,
        triaged_by_sub,
    )
    return len(rows)


async def owner_email(conn: asyncpg.Connection, owner_sub: str) -> str | None:
    """The owner's account email, for takedown notices. None when we do not hold one."""
    return await conn.fetchval("SELECT email FROM account WHERE idp_sub = $1", owner_sub)


async def purge_owner_listings(conn: asyncpg.Connection, owner_sub: str) -> list[str]:
    """Account deletion (spec §9, ADR-014 D8): drop every Author Commons listing and
    published artifact the owner claimed. Runs inside the caller's transaction. Returns
    the stored file paths so the caller can delete them after commit. Reports are kept
    for the record: they reference a book id, not the owner."""
    book_ids = [
        r["book_id"]
        for r in await conn.fetch(
            "SELECT book_id FROM published_book_owner WHERE owner_sub = $1 "
            "UNION SELECT book_id FROM author_commons_entry WHERE owner_sub = $1",
            owner_sub,
        )
    ]
    if not book_ids:
        return []
    paths = [
        r["storage_path"]
        for r in await conn.fetch(
            "SELECT storage_path FROM published_artifact WHERE book_id = ANY($1::text[])",
            book_ids,
        )
    ]
    await conn.execute("DELETE FROM published_artifact WHERE book_id = ANY($1::text[])", book_ids)
    await conn.execute("DELETE FROM author_commons_entry WHERE book_id = ANY($1::text[])", book_ids)
    await conn.execute("DELETE FROM published_book_owner WHERE book_id = ANY($1::text[])", book_ids)
    # Defence in depth: never delete a file that another row still points to.
    if not paths:
        return []
    still_used = {
        r["storage_path"]
        for r in await conn.fetch(
            "SELECT storage_path FROM published_artifact WHERE storage_path = ANY($1::text[])",
            paths,
        )
    }
    return [p for p in paths if p not in still_used]
