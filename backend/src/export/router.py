"""POST /api/v1/export — compile a book.json into a downloadable EPUB.

Unlike /generate and /structure, export is SYNCHRONOUS and KEY-FREE: it compiles
already-generated content, so there is no Anthropic call, no api_key, and no
Redis envelope. It shells out to the Node artifact compiler (see compiler.py).
The request body is the raw book.json and is never logged.

(The default path renders diagrams as a placeholder — no headless Chromium. An
async-job variant with full diagram rendering for large books is a follow-up;
see docs/COMPILE_PIPELINE_PLAN.md.)
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from base64 import b64encode

import redis.asyncio as redis
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse

from backend.config import settings
from backend.src.accounts import repo as accounts_repo
from backend.src.auth.deps import optional_user
from backend.src.auth.principal import Principal
from backend.src.billing.access import has_feature
from backend.src.billing.quota import feature_required
from backend.src.core.log_redaction import get_logger
from backend.src.core.rate_limit import enforce_rate_limit
from backend.src.core.redis_dep import get_redis
from backend.src.export import compiler
from backend.src.export import tasks as export_tasks
from backend.src.export import trust as export_trust
from backend.src.export.schemas import ExportJobStatusResponse, ExportSubmitResponse
from backend.src.trust import publish_gate
from backend.src.trust.access import ProjectAccessError, require_project_access
from backend.src.trust.book_assembly import assemble_project_book

router = APIRouter(prefix="/api/v1", tags=["export"])
log = get_logger("export")

# Generous ceiling for a large book.json (the migrated 17-topic book is ~1.9 MB).
_MAX_BODY_BYTES = 25 * 1024 * 1024

_FORMATS = {
    "epub": ("application/epub+zip", "epub"),
    "pdf": ("application/pdf", "pdf"),
    "docx": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "docx",
    ),
    # A PNG thumbnail of the book's cover — lets the mobile Library show the real
    # cover (the EPUB carries only the vector cover.svg, which the app can't
    # render on-device).
    "cover": ("image/png", "png"),
    # Publish Pack (P2-6 Scope B, docs/superpowers/specs/2026-08-18-publish-pack-scope-b-design.md):
    # a zip bundling the KDP-clean EPUB + raster cover + a metadata sheet + a
    # retailer upload checklist. Always emits a kdp-profile EPUB internally
    # (compiler/src/pack.ts), so it needs no `profile=kdp` from the caller.
    "pack": ("application/zip", "zip"),
}


def _export_gate_feature(fmt: str) -> str:
    """The billing feature key that gates a given export format (T2). `pack`
    reuses the `epub` gate rather than requiring a new, unentitled feature
    grant — it bundles the same KDP-clean EPUB the `epub`/kdp-profile export
    already produces, and no plan defines an `export_pack` feature (see
    docs/superpowers/specs/2026-08-18-publish-pack-scope-b-design.md D5)."""
    return f"export_{'epub' if fmt == 'pack' else fmt}"


def _filename(title: str, ext: str, *, suffix: str | None = None) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", title).strip("-").lower() or "book"
    base = f"{slug[:60]}-{suffix}" if suffix else slug[:60]
    return f"{base}.{ext}"


async def _approval_gate(
    request: Request, principal: Principal | None, raw: bytes, project_id: str | None
):
    """F4: a book sharing topics with a project the caller owns is compiled only when
    that project is approved (see trust/publish_gate.py). Provenance comes from the
    body's own topic ids, so omitting project_id does not skip it. Signed-in callers
    only; anonymous export is not gated (residual, see publish_gate). Fails closed."""
    if principal is None:
        if project_id is not None:
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED, content={"detail": "sign in"}
            )
        return None
    pool = getattr(request.app.state, "db", None)
    if pool is None:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "approval check unavailable"},
        )
    if project_id is not None:
        try:
            uuid.UUID(project_id)
        except ValueError:
            return JSONResponse(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                content={"detail": "invalid project_id"},
            )
    try:
        topic_ids = publish_gate.book_topic_ids(json.loads(raw))
    except (ValueError, TypeError):
        topic_ids = set()
    denied = await publish_gate.check_publish(
        pool,
        sub=principal.sub,
        email=principal.email,
        topic_ids=topic_ids,
        project_id=project_id,
    )
    if denied is None:
        return None
    code, body = denied
    return JSONResponse(status_code=code, content=body)


async def _assembled_body(request: Request, principal: Principal | None, project_id: str | None):
    """F4 server-side assembly (`assemble=true`). Returns (raw_bytes, error_response).

    The compiled book is built from the project's own TOC and latest topic versions,
    never from the client's body. Signed-in, project-owner-or-member only."""
    if principal is None:
        return None, JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED, content={"detail": "sign in"}
        )
    if project_id is None:
        return None, JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": "assemble requires project_id"},
        )
    try:
        pid = uuid.UUID(project_id)
    except ValueError:
        return None, JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": "invalid project_id"},
        )
    pool = getattr(request.app.state, "db", None)
    if pool is None:
        return None, JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "assembly unavailable"},
        )
    async with pool.acquire() as conn:
        account = await accounts_repo.get_or_create_account(
            conn, idp_sub=principal.sub, email=principal.email
        )
        try:
            await require_project_access(conn, account_id=account.id, project_id=pid)
        except ProjectAccessError:
            return None, JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"detail": "no access to this project"},
            )
        book = await assemble_project_book(conn, project_id=pid)
    if book is None:
        return None, JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND, content={"detail": "project not found"}
        )
    raw = json.dumps(book).encode()
    if len(raw) > _MAX_BODY_BYTES:
        return None, JSONResponse(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            content={"detail": "Book is too large to export."},
        )
    return raw, None


@router.post("/export", dependencies=[Depends(enforce_rate_limit)])
async def export_book(
    request: Request,
    format: str = "epub",
    diagrams: bool = False,
    profile: str = "default",
    project_id: str | None = None,
    assemble: bool = False,
    principal: Principal | None = Depends(optional_user),
) -> Response:
    """Compile a book to an artifact. `format`=epub|pdf|docx; `diagrams`=true renders
    Mermaid → SVG (Chromium; much slower); `profile`=default|kdp|epub2 (kdp/epub2
    are epub-only — docs/specs/kdp-clean-export-profile.md,
    docs/superpowers/specs/2026-08-18-epub2-export-profile-design.md)."""
    fmt = format.lower()
    if fmt not in _FORMATS:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": "format must be 'epub', 'pdf', 'docx' or 'pack'."},
        )
    # F4 item 2: a book export needs a signed-in caller. The cover thumbnail is a UI
    # asset and stays open to everyone.
    if fmt != "cover" and principal is None:
        return JSONResponse(status_code=status.HTTP_401_UNAUTHORIZED, content={"detail": "sign in"})
    if profile not in ("default", "kdp", "epub2"):
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": "profile must be 'default', 'kdp' or 'epub2'."},
        )
    if profile in ("kdp", "epub2") and fmt not in ("epub", "pack"):
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "detail": f"the {profile} profile is only supported for format=epub or format=pack."
            },
        )
    media_type, ext = _FORMATS[fmt]

    # Free/Pro export gate (T2, per-feature — T4), mirrored from submit_export
    # below. `cover` is a UI asset (the mobile Library thumbnail, see
    # exportCoverSync in mobile/src/api/client.ts) — NEVER gated, for anyone.
    # Gated only for an authenticated caller (principal is not None); the
    # anonymous/public demo always passes through ungated, and so does any
    # deployment with no DB configured (no account store, no gate — same inline
    # `getattr(request.app.state, "db", None)` pattern as submit_export, not a
    # `Depends(get_conn)`, which would 503 the no-DB demo).
    if fmt != "cover" and principal is not None:
        pool = getattr(request.app.state, "db", None)
        if pool is not None:
            async with pool.acquire() as conn:
                account = await accounts_repo.get_or_create_account(
                    conn, idp_sub=principal.sub, email=principal.email
                )
                gate_feature = _export_gate_feature(fmt)
                if not await has_feature(conn, account_id=account.id, feature=gate_feature):
                    raise feature_required(gate_feature)

    raw = await request.body()
    if len(raw) > _MAX_BODY_BYTES:
        return JSONResponse(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            content={"detail": "Book is too large to export."},
        )
    if assemble:
        raw, error = await _assembled_body(request, principal, project_id)
        if error is not None:
            return error
    denied = await _approval_gate(request, principal, raw, project_id)
    if denied is not None:
        return denied

    try:
        result = await compiler.compile_book(raw, fmt=fmt, diagrams=diagrams, profile=profile)
    except compiler.ExportValidationError as exc:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": str(exc)},
        )
    except compiler.CompilerError:
        # Don't leak subprocess internals to the client; details are logged.
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "Could not compile the book."},
        )
    # F4 compile-time re-check: approval may have been withdrawn while compiling.
    # Nothing leaves the server unless it still passes the gate.
    recheck_denied = await _approval_gate(request, principal, raw, project_id)
    if recheck_denied is not None:
        return recheck_denied

    headers = {
        "Content-Disposition": (
            f'attachment; filename="'
            f'{_filename(result.title, ext, suffix="publish-pack" if fmt == "pack" else None)}"'
        ),
        # Gate 3: count of non-fatal format-drift warnings over the book's
        # content (0 when clean). A review / prompt-drift signal the client
        # can surface without parsing the artifact. Details are logged.
        "X-Content-Warnings": str(len(result.warnings)),
    }

    # Attach the book-level Content Trust Manifest (ADR-015 / SBQ-TRUST-002):
    # compliance (mentible-professional@1.0) + integrity (content_hash) over the
    # compiled artifact. Only for content artifacts (not the cover thumbnail). The
    # manifest is non-secret (to_public_dict), so a base64 header is safe. Best
    # effort — never block a successful export over trust assembly.
    if fmt != "cover":
        try:
            book = json.loads(raw)
            manifest = await asyncio.to_thread(export_trust.export_manifest, book, result.data)
            headers["X-Content-Trust-Manifest"] = b64encode(
                json.dumps(manifest.to_public_dict()).encode()
            ).decode()
        except Exception:
            # raw parsed inside compile_book already, so this is unexpected; log
            # and ship the artifact without the manifest header.
            log.warning("trust_manifest_failed", fmt=fmt)

    return Response(content=result.data, media_type=media_type, headers=headers)


# ── Async export jobs ─────────────────────────────────────────────────────────
# The synchronous handler above stays for `cover` (a sub-second thumbnail) and any
# legacy caller. The endpoints below decouple the (minutes-long, diagram-rendering)
# EPUB/PDF compile from the HTTP request so no single request outlives Cloudflare's
# ~100s proxy timeout — submit → poll → download, each call fast. See tasks.py.

_ASYNC_FORMATS = {"epub", "pdf", "docx", "pack"}


@router.post(
    "/export/jobs",
    response_model=ExportSubmitResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(enforce_rate_limit)],
)
async def submit_export(
    request: Request,
    background: BackgroundTasks,
    format: str = "epub",
    diagrams: bool = False,
    profile: str = "default",
    project_id: str | None = None,
    assemble: bool = False,
    r: redis.Redis = Depends(get_redis),
    principal: Principal | None = Depends(optional_user),
) -> ExportSubmitResponse:
    """Submit a book for async compilation. Returns 202 + job_id; poll
    GET /export/jobs/{id} then download /export/jobs/{id}/artifact.

    Validation that is cheap and definitive (format, size, obvious bad JSON) runs
    synchronously so the client still gets an immediate 4xx; the slow compile is
    deferred to the background task."""
    fmt = format.lower()
    if fmt not in _ASYNC_FORMATS:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": "format must be 'epub', 'pdf', 'docx' or 'pack'."},
        )
    # F4 item 2: exports need a signed-in caller (see export_book).
    if principal is None:
        return JSONResponse(status_code=status.HTTP_401_UNAUTHORIZED, content={"detail": "sign in"})
    if profile not in ("default", "kdp", "epub2"):
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": "profile must be 'default', 'kdp' or 'epub2'."},
        )
    if profile in ("kdp", "epub2") and fmt not in ("epub", "pack"):
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "detail": f"the {profile} profile is only supported for format=epub or format=pack."
            },
        )

    raw = await request.body()
    if len(raw) > _MAX_BODY_BYTES:
        return JSONResponse(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            content={"detail": "Book is too large to export."},
        )
    if assemble:
        raw, error = await _assembled_body(request, principal, project_id)
        if error is not None:
            return error
    # Reject obvious bad input up front (mirrors the sync path's early 422) so the
    # client learns immediately instead of by polling a failed job.
    try:
        compiler.validate_book(raw)
    except compiler.ExportValidationError as exc:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": str(exc)},
        )

    # Free/Pro export gate (T2, per-feature — T4). Gated ONLY for an authenticated
    # caller — the anonymous/public demo (no principal) always passes through
    # ungated, and so does any deployment with no DB configured (no account
    # store, no gate).
    if principal is not None:
        pool = getattr(request.app.state, "db", None)
        if pool is not None:
            async with pool.acquire() as conn:
                account = await accounts_repo.get_or_create_account(
                    conn, idp_sub=principal.sub, email=principal.email
                )
                gate_feature = _export_gate_feature(fmt)
                if not await has_feature(conn, account_id=account.id, feature=gate_feature):
                    raise feature_required(gate_feature)

    denied = await _approval_gate(request, principal, raw, project_id)
    if denied is not None:
        return denied

    # F4 compile-time re-check args: the worker re-runs the same gate after the
    # compile, before it stores or publishes anything. Signed-in callers only.
    recheck_args = None
    pool = getattr(request.app.state, "db", None)
    if principal is not None and pool is not None:
        try:
            topic_ids = publish_gate.book_topic_ids(json.loads(raw))
        except (ValueError, TypeError):
            topic_ids = set()
        recheck_args = {
            "pool": pool,
            "sub": principal.sub,
            "email": principal.email,
            "topic_ids": topic_ids,
            "project_id": project_id,
        }

    job_id = uuid.uuid4()
    await r.set(
        export_tasks.export_status_key(job_id),
        json.dumps({"status": "queued"}),
        ex=settings.export_artifact_ttl_seconds,
    )
    background.add_task(
        export_tasks.run_export,
        job_id=job_id,
        raw_book=raw,
        fmt=fmt,
        diagrams=diagrams,
        profile=profile,
        redis_client=r,
        recheck_args=recheck_args,
    )
    log.info("export_submitted", job_id=str(job_id), fmt=fmt, diagrams=diagrams, bytes=len(raw))
    return ExportSubmitResponse(job_id=job_id, status="queued")


@router.get("/export/jobs/{job_id}", response_model=ExportJobStatusResponse)
async def get_export_job(
    job_id: uuid.UUID,
    r: redis.Redis = Depends(get_redis),
) -> ExportJobStatusResponse:
    """Status of an export job. When done, carries the metadata the client needs
    to present + download the artifact (the bytes come from the artifact route)."""
    raw = await r.get(export_tasks.export_status_key(job_id))
    if raw is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="export job not found")
    payload = json.loads(raw)
    return ExportJobStatusResponse(
        job_id=job_id,
        status=payload.get("status", "queued"),
        error=payload.get("error"),
        title=payload.get("title"),
        filename=payload.get("filename"),
        format=payload.get("format"),
        size=payload.get("size"),
        warnings=payload.get("warnings"),
        trust=payload.get("trust"),
        published=payload.get("published"),
        listed=payload.get("listed"),
    )


@router.get("/export/jobs/{job_id}/artifact")
async def download_export_artifact(
    job_id: uuid.UUID,
    r: redis.Redis = Depends(get_redis),
) -> Response:
    """Stream a finished job's compiled artifact with the download headers. 404
    until the job is done (or after the artifact TTL expires)."""
    status_raw = await r.get(export_tasks.export_status_key(job_id))
    if status_raw is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="export job not found")
    payload = json.loads(status_raw)
    if payload.get("status") != "done":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"export job is {payload.get('status', 'queued')}, not ready",
        )

    data = await r.get(export_tasks.export_artifact_key(job_id))
    if data is None:
        # Status says done but the bytes have expired — treat as gone.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="artifact expired")

    headers = {
        "Content-Disposition": f'attachment; filename="{payload.get("filename", "book")}"',
        "X-Content-Warnings": str(payload.get("warnings", 0)),
    }
    if payload.get("trust"):
        headers["X-Content-Trust-Manifest"] = payload["trust"]
    return Response(
        content=data,
        media_type=payload.get("media_type", "application/octet-stream"),
        headers=headers,
    )
