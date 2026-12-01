"""Author Commons catalog endpoints: listing, detail (metadata only) and owner hide.

No router prefix: every route spells its full path (more routes share this module).
"""

from __future__ import annotations

import re
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, field_validator

from backend.src.accounts import repo as account_repo
from backend.src.auth.deps import require_user
from backend.src.auth.principal import Principal
from backend.src.core.rate_limit import enforce_rate_limit
from backend.src.library import commons_repo, commons_takedown, takedown_mail

router = APIRouter(tags=["author-commons"])

PAGE_SIZE = 20

# Deliberately simple: one @, no spaces, a dot in the domain. Delivery is the real check.
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class CommonsSummary(BaseModel):
    book_id: str
    title: str
    author_name: str
    account_name: str
    version: int
    published_at: datetime
    formats: list[str]
    language: str | None
    cover_svg: str | None
    cover_thumb: str | None = None


class CommonsDetail(CommonsSummary):
    description: str | None


class CommonsListResponse(BaseModel):
    items: list[CommonsSummary]
    total: int
    page: int
    page_size: int


def _summary(e: commons_repo.CommonsEntry) -> CommonsSummary:
    return CommonsSummary(
        book_id=e.book_id,
        title=e.title,
        author_name=e.author_name,
        account_name=e.account_name,
        version=e.version,
        published_at=e.published_at,
        formats=e.formats,
        language=e.language,
        cover_svg=e.cover_svg,
        cover_thumb=e.cover_thumb,
    )


def _pool(request: Request):
    pool = getattr(request.app.state, "db", None)
    if pool is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="the Author Commons is not available",
        )
    return pool


@router.get("/api/v1/author-commons", response_model=CommonsListResponse)
async def list_commons(
    request: Request,
    query: str = "",
    language: str | None = None,
    page: int = Query(1, ge=1),
    _principal: Principal = Depends(require_user),
) -> CommonsListResponse:
    async with _pool(request).acquire() as conn:
        entries, total = await commons_repo.list_live(
            conn,
            query=query,
            language=language or None,
            limit=PAGE_SIZE,
            offset=(page - 1) * PAGE_SIZE,
        )
    return CommonsListResponse(
        items=[_summary(e) for e in entries], total=total, page=page, page_size=PAGE_SIZE
    )


@router.get("/api/v1/author-commons/mine", response_model=list[CommonsSummary])
async def list_my_commons(
    request: Request,
    principal: Principal = Depends(require_user),
) -> list[CommonsSummary]:
    """The caller's own live listings. Declared before `/{book_id}` so "mine" is not read as an id."""
    async with _pool(request).acquire() as conn:
        entries = await commons_repo.list_owned_live(conn, owner_sub=principal.sub)
    return [_summary(e) for e in entries]


@router.get("/api/v1/author-commons/{book_id}", response_model=CommonsDetail)
async def get_commons_entry(
    book_id: str,
    request: Request,
    _principal: Principal = Depends(require_user),
) -> CommonsDetail:
    async with _pool(request).acquire() as conn:
        entry = await commons_repo.get_entry(conn, book_id)
    if entry is None or entry.status != "live":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
    return CommonsDetail(**_summary(entry).model_dump(), description=entry.description)


@router.post("/api/v1/library/{book_id}/hide")
async def hide_commons_entry(
    book_id: str,
    request: Request,
    principal: Principal = Depends(require_user),
) -> dict[str, str]:
    """Owner-only: take a book out of the commons. Keeps the project and every
    stored file; republishing makes it live again."""
    async with _pool(request).acquire() as conn:
        entry = await commons_repo.get_entry(conn, book_id)
        if entry is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
        if entry.owner_sub != principal.sub:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="not the owner")
        if commons_takedown.is_locked(entry.status):
            # An operator took this listing down; the owner cannot change it (spec §3).
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="this book was taken down by Mentible",
            )
        hidden = await commons_repo.hide_if_not_locked(
            conn, book_id=book_id, owner_sub=principal.sub
        )
        if not hidden:
            # An operator flagged or removed it between the read above and this write.
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="this book was taken down by Mentible",
            )
    return {"status": "hidden"}


class ReportIn(BaseModel):
    reason: str = Field(min_length=1, max_length=40)
    description: str = Field(min_length=1, max_length=2000)
    contact_email: str | None = Field(default=None, max_length=320)

    @field_validator("reason")
    @classmethod
    def _known_reason(cls, v: str) -> str:
        if v not in commons_takedown.REPORT_REASONS:
            raise ValueError("unknown reason")
        return v

    @field_validator("contact_email")
    @classmethod
    def _plausible_email(cls, v: str | None) -> str | None:
        if v is None or v.strip() == "":
            return None
        v = v.strip()
        if not _EMAIL_RE.match(v):
            raise ValueError("contact_email is not a valid address")
        return v


class ReportOut(BaseModel):
    id: str
    status: str


@router.post(
    "/api/v1/author-commons/{book_id}/reports",
    status_code=status.HTTP_201_CREATED,
    response_model=ReportOut,
    # Per-identity limit: stops one account flooding the review queue or auto-flagging
    # many books. Fail-open on a limiter outage (see core/rate_limit).
    dependencies=[Depends(enforce_rate_limit)],
)
async def report_commons_entry(
    book_id: str,
    body: ReportIn,
    request: Request,
    principal: Principal = Depends(require_user),
) -> ReportOut:
    """Report a live Author Commons listing (spec §4). The reporter's identity is never
    shown to the author. Auto-flag reasons hide the listing at once (spec §5.1)."""
    pool = _pool(request)
    async with pool.acquire() as conn:
        # Create the account row if this is the reporter's first server call. A report from
        # an account with no row would count as nothing toward the auto-flag threshold.
        reporter = await account_repo.get_or_create_account(
            conn, idp_sub=principal.sub, email=principal.email
        )
        reporter_id = reporter.id
        try:
            report, change = await commons_takedown.file_report(
                conn,
                book_id=book_id,
                reporter_account_id=reporter_id,
                reason=body.reason,
                description=body.description,
                contact_email=body.contact_email,
            )
        except commons_takedown.BookNotFound:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found") from None
        owner = await commons_takedown.owner_email(conn, change.owner_sub) if change else None
    if change is not None:
        await takedown_mail.notify_author_flagged(to=owner, title=change.title, reason=body.reason)
    return ReportOut(id=str(report.id), status=report.status)
