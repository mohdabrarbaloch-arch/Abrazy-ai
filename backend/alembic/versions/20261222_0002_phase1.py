"""Phase 1: honest automations, approvals, account safety

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-22
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels = None
depends_on = None

NEW_COLUMNS = {
    "users": [
        sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"),
    ],
    "tasks": [sa.Column("started_at", sa.DateTime(timezone=True), nullable=True)],
    "automations": [
        sa.Column("timezone", sa.String(64), nullable=False, server_default="UTC"),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_status", sa.String(16), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("failure_count", sa.Integer(), nullable=False, server_default="0"),
    ],
}

# Starter automations that were created for users as "active" but never ran. Now that schedules
# work, leaving them on would start spending LLM credits nobody asked for.
SEEDED_TITLES = [
    "Python Seekho — 31-Day Content + Video + Presenter Frames",
    "Daily Morning Work Briefing",
    "Competitor & Industry Pricing Monitor",
    "Autonomous AI Software Engineer – 30 Day Challenge",
    "Personal Health & Workout Routine Sync",
]


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    for table, columns in NEW_COLUMNS.items():
        have = {c["name"] for c in insp.get_columns(table)}
        for col in columns:
            if col.name not in have:
                op.add_column(table, col)
    if "ix_automations_next_run_at" not in {i["name"] for i in insp.get_indexes("automations")}:
        op.create_index("ix_automations_next_run_at", "automations", ["next_run_at"])

    if not insp.has_table("pending_actions"):
        op.create_table(
            "pending_actions",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("tool", sa.String(64), nullable=False),
            sa.Column("args", sa.JSON(), nullable=False),
            sa.Column("summary", sa.Text(), nullable=False),
            sa.Column("status", sa.String(16), nullable=False),
            sa.Column("result", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_pending_actions_user_id", "pending_actions", ["user_id"])
        op.create_index("ix_pending_actions_status", "pending_actions", ["status"])

    automations = sa.table("automations", sa.column("title", sa.String), sa.column("is_active", sa.Boolean))
    op.execute(automations.update().where(automations.c.title.in_(SEEDED_TITLES)).values(is_active=False))

    # Every integration saved so far was simulated: "connect" stored a random string instead of
    # the user's key. Mark them disconnected so the UI stops claiming they work.
    integrations = sa.table("integrations", sa.column("status", sa.String), sa.column("access_token", sa.Text),
                            sa.column("refresh_token", sa.Text))
    op.execute(integrations.update().values(status="disconnected", access_token=None, refresh_token=None))


def downgrade() -> None:
    op.drop_table("pending_actions")
    op.drop_index("ix_automations_next_run_at", table_name="automations")
    for table, columns in NEW_COLUMNS.items():
        with op.batch_alter_table(table) as batch:
            for col in columns:
                batch.drop_column(col.name)
