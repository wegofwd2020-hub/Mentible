"""F4 item 1: a Commons listing is linked to its trust project, and withdrawing a
project approval unpublishes that project's live listings (hidden, artifacts dropped).

Runs the real SQL-issuing repo functions against a recording connection, so the
statements and their arguments are checked. Real Postgres behaviour is covered by the
DB-backed CI job."""

from __future__ import annotations

import uuid

from backend.src.library import commons_repo


class _Conn:
    def __init__(self, hidden_rows=()):
        self.fetch_calls: list[tuple] = []
        self.execute_calls: list[tuple] = []
        self._hidden = [{"book_id": b} for b in hidden_rows]

    async def fetch(self, sql, *args):
        self.fetch_calls.append((sql, args))
        return self._hidden

    async def execute(self, sql, *args):
        self.execute_calls.append((sql, args))


async def test_unpublish_hides_only_live_listings_of_the_project():
    pid = uuid.uuid4()
    conn = _Conn(hidden_rows=["book-a", "book-b"])
    hidden = await commons_repo.unpublish_project_listings(conn, project_id=pid)
    assert hidden == ["book-a", "book-b"]
    sql, args = conn.fetch_calls[0]
    assert "SET status = 'hidden'" in sql
    assert "project_id = $1 AND status = 'live'" in sql  # flagged/removed untouched
    assert args == (pid,)


async def test_unpublish_drops_downloadable_artifacts_for_hidden_books():
    conn = _Conn(hidden_rows=["book-a"])
    await commons_repo.unpublish_project_listings(conn, project_id=uuid.uuid4())
    sql, args = conn.execute_calls[0]
    assert "DELETE FROM published_artifact" in sql
    assert args == (["book-a"],)


async def test_unpublish_with_no_live_listings_deletes_nothing():
    conn = _Conn(hidden_rows=[])
    hidden = await commons_repo.unpublish_project_listings(conn, project_id=uuid.uuid4())
    assert hidden == []
    assert conn.execute_calls == []


async def test_upsert_publish_records_the_trust_project_on_insert_and_update():
    class _Upsert(_Conn):
        async def fetchrow(self, sql, *args):
            self.fetch_calls.append((sql, args))
            return {
                "book_id": "b1",
                "owner_sub": "o",
                "title": "t",
                "author_name": "a",
                "account_name": "acc",
                "version": 1,
                "published_at": None,
                "cover_svg": None,
                "description": None,
                "language": "en",
                "formats": ["epub"],
                "status": "live",
                "updated_at": None,
                "cover_thumb": None,
                "flag_reason": None,
                "flagged_at": None,
            }

    conn = _Upsert()
    pid = uuid.uuid4()
    await commons_repo.upsert_publish(
        conn,
        book_id="b1",
        owner_sub="o",
        title="t",
        author_name="a",
        account_name="acc",
        description=None,
        language="en",
        cover_svg=None,
        fmt="epub",
        bump_version=True,
        cover_thumb=None,
        project_id=pid,
    )
    sql, args = conn.fetch_calls[0]
    # Regression: a Python-style comment in the SQL string is a syntax error in Postgres.
    assert not any(line.lstrip().startswith("#") for line in sql.splitlines())
    assert "project_id" in sql
    assert "COALESCE(EXCLUDED.project_id, author_commons_entry.project_id)" in sql
    assert args[-1] == pid


def test_republish_without_project_keeps_existing_link():
    """Review finding: a republish with no project link must not clear the stored one,
    or a later approval withdrawal would stop unpublishing the listing (fail-open)."""
    import inspect

    src = inspect.getsource(commons_repo.upsert_publish)
    assert "COALESCE(EXCLUDED.project_id, author_commons_entry.project_id)" in src
