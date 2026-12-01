"""Takedown notices for Author Commons (spec §7). Best-effort: a failed send is logged and
never undoes the state change it reports. Only the listing title and a reason category
go into the email. The reporter's identity is never included."""

from __future__ import annotations

from html import escape

from backend.src.core.log_redaction import get_logger
from backend.src.email.sender import send_html_email

log = get_logger(__name__)

REASON_LABELS: dict[str, str] = {
    "copyright": "a copyright claim",
    "defamation_or_harassment": "a complaint about defamation or harassment",
    "harmful_or_illegal": "a report of harmful or illegal content",
    "impersonation": "a report of impersonation",
    "other": "a report",
}


def _page(title: str, paragraphs: list[str]) -> str:
    body = "".join(f"<p>{p}</p>" for p in paragraphs)
    return (
        '<html><body style="font-family:Inter,Arial,sans-serif;line-height:1.5">'
        f'<h2 style="font-family:Georgia,serif">{escape(title)}</h2>{body}'
        '<p style="color:#666;font-size:12px">Mentible · Author Commons</p>'
        "</body></html>"
    )


async def _send(to: str | None, subject: str, html: str) -> None:
    if not to:
        log.info("commons_takedown_mail_skipped", reason="no_address")
        return
    try:
        ok = await send_html_email(to=to, subject=subject, html_body=html)
        if not ok:
            log.warning("commons_takedown_mail_rejected", subject=subject)
    except Exception:  # notification must not fail the request
        log.error("commons_takedown_mail_failed", subject=subject)


async def notify_author_flagged(*, to: str | None, title: str, reason: str) -> None:
    label = REASON_LABELS.get(reason, REASON_LABELS["other"])
    html = _page(
        "Your book has been temporarily hidden",
        [
            f"<b>{escape(title)}</b> was hidden from Author Commons while we review "
            f"{escape(label)} about it.",
            "You can't republish it while the review is open. If you have a reply, "
            "reply to this email and it will reach the review team.",
        ],
    )
    await _send(to, "Your Author Commons listing is under review", html)


async def notify_author_removed(*, to: str | None, title: str) -> None:
    html = _page(
        "Your book has been removed from Author Commons",
        [
            f"<b>{escape(title)}</b> was removed from Author Commons after review.",
            "Your copy in your Library is not affected. If you believe this was a mistake, "
            "reply to this email.",
        ],
    )
    await _send(to, "Your Author Commons listing was removed", html)


async def notify_author_restored(*, to: str | None, title: str) -> None:
    html = _page(
        "Your book is back on Author Commons",
        [f"<b>{escape(title)}</b> has been reviewed and is visible on Author Commons again."],
    )
    await _send(to, "Your Author Commons listing is back", html)


async def notify_reporter(*, to: str | None, title: str, outcome: str) -> None:
    """outcome: 'dismissed' | 'actioned'. Sent only when the reporter left a contact email."""
    if outcome == "actioned":
        text = "We reviewed it and took action on the listing."
    else:
        text = "We reviewed it and did not find a reason to act on the listing."
    html = _page(
        "Update on your Author Commons report",
        [f"About <b>{escape(title)}</b>: {text}"],
    )
    await _send(to, "Update on your Author Commons report", html)
