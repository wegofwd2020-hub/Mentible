"""Author Commons catalog access (author_commons_entry). Metadata only."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

import asyncpg


class CommonsLocked(Exception):
    """The listing is flagged or removed by an operator; the owner cannot republish it."""


@dataclass
class CommonsEntry:
    book_id: str
    owner_sub: str
    title: str
    author_name: str
    account_name: str
    version: int
    published_at: datetime
    cover_svg: str | None  # SVG markup of the book's metadata.coverSvg
    cover_thumb: str | None  # data:image/jpeg;base64 of metadata.coverThumb
    description: str | None
    language: str | None
    formats: list[str]
    status: str  # "live" | "hidden"


def _row(r: asyncpg.Record) -> CommonsEntry:
    return CommonsEntry(
        book_id=r["book_id"],
        owner_sub=r["owner_sub"],
        title=r["title"],
        author_name=r["author_name"],
        account_name=r["account_name"],
        version=r["version"],
        published_at=r["published_at"],
        cover_svg=r["cover_svg"],
        cover_thumb=r["cover_thumb"],
        description=r["description"],
        language=r["language"],
        formats=list(r["formats"]),
        status=r["status"],
    )


async def get_entry(conn: asyncpg.Connection, book_id: str) -> CommonsEntry | None:
    r = await conn.fetchrow("SELECT * FROM author_commons_entry WHERE book_id = $1", book_id)
    return _row(r) if r else None


async def upsert_publish(
    conn: asyncpg.Connection,
    *,
    book_id: str,
    owner_sub: str,
    title: str,
    author_name: str,
    account_name: str,
    description: str | None,
    language: str | None,
    cover_svg: str | None,
    fmt: str,
    bump_version: bool,
    cover_thumb: str | None = None,
    project_id: uuid.UUID | str | None = None,
) -> CommonsEntry:
    """Create or update the catalog row, set it live, and add `fmt` to formats.
    `version` increments on conflict only when `bump_version`. `owner_sub` is never
    changed on conflict. `cover_thumb` is the shelf thumbnail (a JPEG data URI)."""
    # project_id: a republish without a project link keeps the stored one (COALESCE).
    r = await conn.fetchrow(
        """
        INSERT INTO author_commons_entry
            (book_id, owner_sub, title, author_name, account_name, version,
             published_at, cover_svg, description, language, formats, status, updated_at,
             cover_thumb, project_id)
        VALUES ($1, $2, $3, $4, $5, 1, now(), $6, $7, $8, ARRAY[$9::text], 'live', now(),
                $11, $12)
        ON CONFLICT (book_id) DO UPDATE SET
            title        = EXCLUDED.title,
            author_name  = EXCLUDED.author_name,
            account_name = EXCLUDED.account_name,
            cover_svg    = EXCLUDED.cover_svg,
            cover_thumb  = EXCLUDED.cover_thumb,
            project_id   = COALESCE(EXCLUDED.project_id, author_commons_entry.project_id),
            description  = EXCLUDED.description,
            language     = EXCLUDED.language,
            formats      = ARRAY(
                SELECT DISTINCT unnest(author_commons_entry.formats || ARRAY[$9::text])
                ORDER BY 1),
            version      = author_commons_entry.version + CASE WHEN $10 THEN 1 ELSE 0 END,
            published_at = now(),
            status       = 'live',
            updated_at   = now()
        -- An operator's flag or removal is not undone by the owner republishing.
        WHERE author_commons_entry.status NOT IN ('flagged', 'removed')
        RETURNING *
        """,
        book_id,
        owner_sub,
        title,
        author_name,
        account_name,
        cover_svg,
        description,
        language,
        fmt,
        bump_version,
        cover_thumb,
        project_id,
    )
    if r is None:
        # The conflict row was locked by an operator (flagged or removed): no catalog write.
        raise CommonsLocked(book_id)
    return _row(r)


async def hide_if_not_locked(conn: asyncpg.Connection, *, book_id: str, owner_sub: str) -> bool:
    """Owner Hide as one conditional write. Returns False if an operator has flagged or
    removed the listing (so the owner's hide cannot overwrite the lock)."""
    r = await conn.fetchrow(
        """
        UPDATE author_commons_entry
        SET status = 'hidden', updated_at = now()
        WHERE book_id = $1 AND owner_sub = $2 AND status NOT IN ('flagged', 'removed')
        RETURNING book_id
        """,
        book_id,
        owner_sub,
    )
    return r is not None


async def set_status(conn: asyncpg.Connection, *, book_id: str, status: str) -> None:
    await conn.execute(
        "UPDATE author_commons_entry SET status = $2, updated_at = now() WHERE book_id = $1",
        book_id,
        status,
    )


_LIST_OWNED_LIVE = r"""
SELECT * FROM author_commons_entry
WHERE owner_sub = $1 AND status = 'live'
ORDER BY published_at DESC, book_id
"""


async def list_owned_live(conn: asyncpg.Connection, *, owner_sub: str) -> list[CommonsEntry]:
    """The caller's own live listings, for the Recall list. Hidden ones are excluded:
    there is nothing left to recall."""
    rows = await conn.fetch(_LIST_OWNED_LIVE, owner_sub)
    return [_row(r) for r in rows]


def _escape_like(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


_COUNT_LIVE = r"""
SELECT count(*) FROM author_commons_entry
WHERE status = 'live'
  AND (title ILIKE $1 ESCAPE '\' OR author_name ILIKE $1 ESCAPE '\')
  AND ($2::text IS NULL OR language = $2)
"""
_LIST_LIVE = r"""
SELECT * FROM author_commons_entry
WHERE status = 'live'
  AND (title ILIKE $1 ESCAPE '\' OR author_name ILIKE $1 ESCAPE '\')
  AND ($2::text IS NULL OR language = $2)
ORDER BY published_at DESC, book_id
LIMIT $3 OFFSET $4
"""


async def list_live(
    conn: asyncpg.Connection,
    *,
    query: str,
    language: str | None,
    limit: int,
    offset: int,
) -> tuple[list[CommonsEntry], int]:
    pattern = f"%{_escape_like(query)}%"
    total = await conn.fetchval(_COUNT_LIVE, pattern, language)
    rows = await conn.fetch(_LIST_LIVE, pattern, language, limit, offset)
    return [_row(r) for r in rows], total


async def unpublish_project_listings(conn: asyncpg.Connection, *, project_id) -> list[str]:
    """F4 item 1: hide every live listing published from this trust project, and drop its
    downloadable artifacts. Hidden (not removed): the owner may republish after
    re-approval. Operator flags and removals are untouched. Returns the hidden book ids."""
    rows = await conn.fetch(
        """
        UPDATE author_commons_entry
           SET status = 'hidden', updated_at = now()
         WHERE project_id = $1 AND status = 'live'
        RETURNING book_id
        """,
        project_id,
    )
    book_ids = [r["book_id"] for r in rows]
    if book_ids:
        await conn.execute(
            "DELETE FROM published_artifact WHERE book_id = ANY($1::text[])", book_ids
        )
    return book_ids
