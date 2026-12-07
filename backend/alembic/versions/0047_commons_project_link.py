"""Author Commons listings link back to their trust project (F4 item 1).

`project_id` records which trust project a listing was published from, so a withdrawn
approval can unpublish that project's live listings. Legacy rows stay NULL and are not
auto-unpublished; see the F4 status doc.

Revision ID: 0047
Revises: 0046
"""

from alembic import op

revision = "0047"
down_revision = "0046"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE author_commons_entry ADD COLUMN IF NOT EXISTS project_id uuid NULL")
    op.execute(
        "CREATE INDEX IF NOT EXISTS author_commons_entry_project_idx "
        "ON author_commons_entry (project_id) WHERE project_id IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS author_commons_entry_project_idx")
    op.execute("ALTER TABLE author_commons_entry DROP COLUMN IF EXISTS project_id")
