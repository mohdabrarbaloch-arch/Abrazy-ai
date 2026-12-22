"""Room for picture avatars; remove invented memories

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-22
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels = None
depends_on = None

# Opening the memory page used to write these 15 notes into every account, and they were then sent
# to the model as facts about the user. The start of the text must match too, so a user's own note
# with the same title stays.
DEMO_NOTES = {
    "Morning Routine Briefing": "Daily sync on critical tasks",
    "Weekly Goals Review": "Reviewing OKRs, active agent squad",
    "Sprint Velocity Check": "Tracking task turnaround speed",
    "Abrazy Platform Architecture": "Core OS specifications: Social Brain",
    "AI Agent Marketplace": "Discover and deploy official specialized",
    "Living Memory Graph v2": "Persistent force-directed knowledge graph",
    "30 Day Content Challenge": "High-intensity multi-platform",
    "Video Scripts Library": "Categorized viral hooks",
    "Audience Growth Loops": "Automated engagement funnels",
    "Social Media Strategy": "Omnichannel publishing schedules",
    "Brand Guidelines & Voice": "Teamily Green color harmony",
    "Shoot Kit Templates": "Standardized B-roll shot lists",
    "GPU Rendering Workflow": "Fast ffmpeg video rendering",
    "Asset & Media Library": "Centralized repository for high-res",
    "Local LLM Cluster Setup": "Hybrid cloud and local inference",
}


def upgrade() -> None:
    with op.batch_alter_table("agents") as t:
        t.alter_column("avatar", existing_type=sa.String(10), type_=sa.String(500), existing_nullable=False)

    nodes = sa.table("memory_nodes", sa.column("id"), sa.column("title"), sa.column("content"))
    links = sa.table("memory_links", sa.column("source_id"), sa.column("target_id"))
    demo = sa.or_(*(sa.and_(nodes.c.title == t, nodes.c.content.like(f"{c}%")) for t, c in DEMO_NOTES.items()))
    ids = sa.select(nodes.c.id).where(demo)
    op.execute(links.delete().where(sa.or_(links.c.source_id.in_(ids), links.c.target_id.in_(ids))))
    op.execute(nodes.delete().where(demo))


def downgrade() -> None:
    op.execute("UPDATE agents SET avatar = '🤖' WHERE length(avatar) > 10")
    with op.batch_alter_table("agents") as t:
        t.alter_column("avatar", existing_type=sa.String(500), type_=sa.String(10), existing_nullable=False)
