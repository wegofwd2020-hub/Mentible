"""Operator takedown API for Author Commons (spec §6). Super-admin only; every action is
written to admin_audit in the same transaction as the change (ADR-020 D5).

- GET  /api/v1/admin/commons/reports                      open reports, newest first
- POST /api/v1/admin/commons/reports/{id}/triage          dismiss | flag | remove
- POST /api/v1/admin/commons/entries/{book_id}/restore    flagged → live

Metadata only: the operator sees the report text and listing title, never private
content. Member emails are sent after commit and never block the action.
"""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field

from backend.src.admin import audit
from backend.src.auth.deps import require_super_admin
from backend.src.auth.principal import Principal
from backend.src.core.log_redaction import get_logger
from backend.src.library import commons_takedown, takedown_mail

log = get_logger(__name__)

router = APIRouter(prefix="/api/v1/admin/commons", tags=["admin-commons"])

PAGE_SIZE = 50


class ReportRow(BaseModel):
    id: str
    book_id: str
    title: str | None
    book_status: str | None
    reason: str
    description: str
    contact_email: str | None
    status: str
    created_at: str


class ReportList(BaseModel):
    items: list[ReportRow]
    total: int
    page: int
    page_size: int


class TriageIn(BaseModel):
    action: Literal["dismiss", "flag", "remove"]
    note: str | None = Field(default=None, max_length=2000)


class TriageOut(BaseModel):
    report_id: str
    report_status: str
    book_id: str
    book_status: str | None


class RestoreOut(BaseModel):
    book_id: str
    book_status: str


def _pool(request: Request):
    pool = getattr(request.app.state, "db", None)
    if pool is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Author Commons is not available",
        )
    return pool


def _target(book_id: str) -> str:
    # admin_audit.target_sub is free text; prefix keeps commons rows distinct from users.
    return f"commons:{book_id}"


@router.get("/reports", response_model=ReportList)
async def list_open_reports(
    request: Request,
    page: int = Query(1, ge=1),
    _admin: Principal = Depends(require_super_admin),
) -> ReportList:
    async with _pool(request).acquire() as conn:
        rows, total = await commons_takedown.list_reports(
            conn, status="open", limit=PAGE_SIZE, offset=(page - 1) * PAGE_SIZE
        )
    return ReportList(
        items=[
            ReportRow(
                id=str(r.id),
                book_id=r.book_id,
                title=title,
                book_status=book_status,
                reason=r.reason,
                description=r.description,
                contact_email=r.contact_email,
                status=r.status,
                created_at=r.created_at.isoformat(),
            )
            for r, title, book_status in rows
        ],
        total=total,
        page=page,
        page_size=PAGE_SIZE,
    )


@router.post("/reports/{report_id}/triage", response_model=TriageOut)
async def triage_report(
    report_id: uuid.UUID,
    body: TriageIn,
    request: Request,
    admin: Principal = Depends(require_super_admin),
) -> TriageOut:
    pool = _pool(request)
    async with pool.acquire() as conn:
        report = await commons_takedown.get_report(conn, report_id)
        if report is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="report not found")
        if report.status != "open":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="report already closed"
            )

        change = None
        async with conn.transaction():
            if body.action in ("flag", "remove"):
                book_action = "flag" if body.action == "flag" else "remove"
                try:
                    change = await commons_takedown.apply_book_action(
                        conn,
                        book_id=report.book_id,
                        action=book_action,
                        flag_reason=report.reason,
                    )
                except commons_takedown.BookNotFound:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND, detail="listing not found"
                    ) from None
                except commons_takedown.TransitionError as e:
                    # Already flagged (auto-flag at intake) is fine for a flag action.
                    if not (body.action == "flag" and e.current == "flagged"):
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail=f"listing is {e.current}; cannot {body.action}",
                        ) from None
            new_report_status = "dismissed" if body.action == "dismiss" else "actioned"
            closed = await commons_takedown.close_report(
                conn,
                report_id=report_id,
                status=new_report_status,
                note=body.note,
                triaged_by_sub=admin.sub,
            )
            if closed is None:
                # Lost a race with another operator; roll back this transaction.
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT, detail="report already closed"
                )
            await audit.record(
                conn,
                actor_sub=admin.sub,
                actor_email=admin.email,
                action=f"commons.report.{body.action}",
                target_sub=_target(report.book_id),
            )
            book = await conn.fetchrow(
                "SELECT status, title, owner_sub FROM author_commons_entry WHERE book_id = $1",
                report.book_id,
            )
            owner_to = await commons_takedown.owner_email(conn, book["owner_sub"]) if book else None

    book_status = book["status"] if book else None
    title = book["title"] if book else "(listing removed)"

    # Notifications go out after commit. They never change the outcome.
    if change is not None and body.action == "flag":
        await takedown_mail.notify_author_flagged(to=owner_to, title=title, reason=report.reason)
    if change is not None and body.action == "remove":
        await takedown_mail.notify_author_removed(to=owner_to, title=title)
    if report.contact_email:
        await takedown_mail.notify_reporter(
            to=report.contact_email,
            title=title,
            outcome="dismissed" if body.action == "dismiss" else "actioned",
        )

    log.info(
        "commons.report.triaged",
        report_id=str(report_id),
        action=body.action,
        book_id=report.book_id,
    )
    return TriageOut(
        report_id=str(report_id),
        report_status=new_report_status,
        book_id=report.book_id,
        book_status=book_status,
    )


@router.post("/entries/{book_id}/restore", response_model=RestoreOut)
async def restore_entry(
    book_id: str,
    request: Request,
    admin: Principal = Depends(require_super_admin),
) -> RestoreOut:
    pool = _pool(request)
    async with pool.acquire() as conn:
        async with conn.transaction():
            try:
                change = await commons_takedown.apply_book_action(
                    conn, book_id=book_id, action="restore"
                )
            except commons_takedown.BookNotFound:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="not found"
                ) from None
            except commons_takedown.TransitionError as e:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"listing is {e.current}; only a flagged listing can be restored",
                ) from None
            # Earlier reports are closed so they cannot re-flag the restored listing.
            await commons_takedown.close_open_reports_for_book(
                conn,
                book_id=book_id,
                note="closed on restore",
                triaged_by_sub=admin.sub,
            )
            await audit.record(
                conn,
                actor_sub=admin.sub,
                actor_email=admin.email,
                action="commons.entry.restore",
                target_sub=_target(book_id),
            )
            owner_to = await commons_takedown.owner_email(conn, change.owner_sub)
    await takedown_mail.notify_author_restored(to=owner_to, title=change.title)
    return RestoreOut(book_id=book_id, book_status=change.current)
