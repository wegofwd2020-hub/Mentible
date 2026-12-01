"""Pure policy for Author Commons takedown: legal state moves, lock rules, reason set, and
the notice emails. No database. Spec: docs/specs/author-commons-takedown-spec.md."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from backend.src.library import commons_takedown, takedown_mail


@pytest.mark.parametrize(
    ("current", "action", "expected"),
    [
        ("live", "flag", "flagged"),
        ("flagged", "restore", "live"),
        ("live", "remove", "removed"),
        ("flagged", "remove", "removed"),
        ("hidden", "remove", "removed"),
    ],
)
def test_legal_transitions(current, action, expected):
    assert commons_takedown.next_status(current, action) == expected


@pytest.mark.parametrize(
    ("current", "action"),
    [
        ("hidden", "flag"),  # owner-hidden books are not flagged; remove them instead
        ("removed", "flag"),
        ("removed", "restore"),  # removal is terminal for the public copy
        ("live", "restore"),
        ("flagged", "flag"),
        ("removed", "remove"),
    ],
)
def test_illegal_transitions_raise(current, action):
    with pytest.raises(commons_takedown.TransitionError) as exc:
        commons_takedown.next_status(current, action)
    assert exc.value.current == current
    assert exc.value.action == action


def test_locked_states_are_operator_controlled():
    assert commons_takedown.is_locked("flagged")
    assert commons_takedown.is_locked("removed")
    assert not commons_takedown.is_locked("live")
    assert not commons_takedown.is_locked("hidden")


def test_reason_set_matches_spec():
    assert set(commons_takedown.REPORT_REASONS) == {
        "copyright",
        "defamation_or_harassment",
        "harmful_or_illegal",
        "impersonation",
        "other",
    }
    # Auto-flag reasons must be a subset of the reasons (spec §5.1, proposed defaults).
    assert commons_takedown.AUTO_FLAG_REASONS <= set(commons_takedown.REPORT_REASONS)
    assert "copyright" not in commons_takedown.AUTO_FLAG_REASONS


def test_report_request_rejects_unknown_reason_and_bad_email():
    from pydantic import ValidationError

    from backend.src.library.commons_router import ReportIn

    with pytest.raises(ValidationError):
        ReportIn(reason="vibes", description="x")
    with pytest.raises(ValidationError):
        ReportIn(reason="copyright", description="x", contact_email="not-an-email")
    ok = ReportIn(reason="copyright", description="x", contact_email="  rights@example.org ")
    assert ok.contact_email == "rights@example.org"
    assert ReportIn(reason="other", description="x", contact_email="  ").contact_email is None


@pytest.mark.asyncio
async def test_author_notice_escapes_title_and_names_reason_not_reporter():
    with patch.object(takedown_mail, "send_html_email", new=AsyncMock(return_value=True)) as send:
        await takedown_mail.notify_author_flagged(
            to="author@example.org",
            title="<script>x</script> Algebra",
            reason="impersonation",
        )
    kwargs = send.await_args.kwargs
    assert kwargs["to"] == "author@example.org"
    assert "<script>" not in kwargs["html_body"]
    assert "&lt;script&gt;" in kwargs["html_body"]
    # Prose label, not the raw enum key.
    assert "a report of impersonation" in kwargs["html_body"]
    assert "_or_" not in kwargs["html_body"]


@pytest.mark.asyncio
async def test_notice_skipped_without_address_and_failure_never_raises():
    with patch.object(takedown_mail, "send_html_email", new=AsyncMock()) as send:
        await takedown_mail.notify_author_removed(to=None, title="T")
    send.assert_not_awaited()

    with patch.object(
        takedown_mail, "send_html_email", new=AsyncMock(side_effect=RuntimeError("down"))
    ):
        await takedown_mail.notify_author_removed(to="a@example.org", title="T")  # must not raise


@pytest.mark.parametrize(
    ("reporters", "threshold", "expected"),
    [(1, 1, True), (1, 3, False), (2, 3, False), (3, 3, True), (4, 3, True), (0, 0, False)],
)
def test_should_auto_flag(reporters, threshold, expected):
    assert commons_takedown.should_auto_flag(reporters, threshold) is expected
