"""Author Commons takedown: flagged/removed states, flag metadata, report intake.

Adds two states to the Commons `status` seam (ADR-021 D3; spec
docs/specs/author-commons-takedown-spec.md §3):

- `flagged`: hidden from all members pending operator review. Reversible (restore).
- `removed`: hidden from all members, terminal for the public copy. The owner cannot
  republish it; only an operator can change it.

`flag_reason` and `flagged_at` record why a listing was taken down. `commons_report`
stores reports from members and rights holders. `book_id` has no foreign key because a
listing can be removed while its reports must stay for the record.

Revision ID: 0046
Revises: 0045
"""

from alembic import op

revision = "0046"
down_revision = "0045"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE author_commons_entry "
        "DROP CONSTRAINT IF EXISTS author_commons_entry_status_check"
    )
    op.execute(
        "ALTER TABLE author_commons_entry ADD CONSTRAINT author_commons_entry_status_check "
        "CHECK (status IN ('live', 'hidden', 'flagged', 'removed'))"
    )
    op.execute(
        "ALTER TABLE author_commons_entry "
        "ADD COLUMN flag_reason text, "
        "ADD COLUMN flagged_at timestamptz"
    )
    op.execute(
        """
        CREATE TABLE commons_report (
            id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            book_id             text NOT NULL,
            reporter_account_id uuid REFERENCES account(id) ON DELETE SET NULL,
            reason              text NOT NULL CHECK (reason IN (
                                    'copyright', 'defamation_or_harassment',
                                    'harmful_or_illegal', 'impersonation', 'other')),
            description         text NOT NULL CHECK (char_length(description) BETWEEN 1 AND 2000),
            contact_email       text CHECK (char_length(contact_email) <= 320),
            status              text NOT NULL DEFAULT 'open'
                                CHECK (status IN ('open', 'dismissed', 'actioned')),
            triage_note         text CHECK (char_length(triage_note) <= 2000),
            triaged_by_sub      text,
            triaged_at          timestamptz,
            created_at          timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX commons_report_open_idx ON commons_report (created_at DESC) "
        "WHERE status = 'open'"
    )
    op.execute("CREATE INDEX commons_report_book_idx ON commons_report (book_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS commons_report")
    op.execute("ALTER TABLE author_commons_entry DROP COLUMN IF EXISTS flagged_at")
    op.execute("ALTER TABLE author_commons_entry DROP COLUMN IF EXISTS flag_reason")
    op.execute(
        "UPDATE author_commons_entry SET status = 'hidden' WHERE status IN ('flagged', 'removed')"
    )
    op.execute(
        "ALTER TABLE author_commons_entry DROP CONSTRAINT IF EXISTS author_commons_entry_status_check"
    )
    op.execute(
        "ALTER TABLE author_commons_entry ADD CONSTRAINT author_commons_entry_status_check "
        "CHECK (status IN ('live', 'hidden'))"
    )
