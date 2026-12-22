"""Memory Graph API Routes - Abrazy AI the caller's own knowledge graph."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.access import get_owned
from app.api.deps import get_current_user, get_db
from app.models import MemoryLink, MemoryNode, User

router = APIRouter()


@router.get("/graph")
async def get_memory_graph(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """
    Get force-directed knowledge graph for memory overview.
    Compatible with react-force-graph-2d. Empty until the user has memories.
    """
    effective_user = user

    # Fetch user's memory nodes with link relationships
    result = await db.execute(
        select(MemoryNode)
        .where(MemoryNode.user_id == effective_user.id)
        .options(selectinload(MemoryNode.outgoing_links), selectinload(MemoryNode.incoming_links))
        .order_by(MemoryNode.created_at.desc())
    )
    nodes = result.scalars().all()

    # Fetch all links connecting existing nodes
    node_ids = [n.id for n in nodes]
    links_result = await db.execute(
        select(MemoryLink).where(
            MemoryLink.source_id.in_(node_ids), MemoryLink.target_id.in_(node_ids)
        )
    )
    links = links_result.scalars().all()

    nodes_data = [
        {
            "id": node.id,
            "title": node.title,
            "category": node.category,
            "color": node.color,
            "size": node.size,
            "content": node.content,
            "created_at": node.created_at.isoformat() if node.created_at else "",
            "updated_at": node.updated_at.isoformat() if node.updated_at else "",
        }
        for node in nodes
    ]

    links_data = [
        {
            "id": link.id,
            "source": link.source_id,
            "target": link.target_id,
            "strength": link.strength,
            "label": link.label,
        }
        for link in links
    ]

    return {
        "nodes": nodes_data,
        "links": links_data,
        "stats": {
            "total_nodes": len(nodes_data),
            "total_links": len(links_data),
            "unlinked": sum(1 for n in nodes if not n.outgoing_links and not n.incoming_links),
        },
    }


@router.get("/topics")
async def get_memory_topics(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Get topic categories with counts and connection metrics for filter pills and sidebar."""
    effective_user = user

    # Count nodes by category
    result = await db.execute(
        select(MemoryNode.category, func.count(MemoryNode.id).label("count"))
        .where(MemoryNode.user_id == effective_user.id)
        .group_by(MemoryNode.category)
        .order_by(func.count(MemoryNode.id).desc())
    )
    categories = result.all()

    topics = []
    for category, node_count in categories:
        node_ids_result = await db.execute(
            select(MemoryNode.id).where(MemoryNode.category == category, MemoryNode.user_id == effective_user.id)
        )
        node_ids = [row[0] for row in node_ids_result.all()]

        if node_ids:
            links_result = await db.execute(
                select(func.count(MemoryLink.id)).where(
                    (MemoryLink.source_id.in_(node_ids)) | (MemoryLink.target_id.in_(node_ids))
                )
            )
            connection_count = links_result.scalar() or 0
        else:
            connection_count = 0

        topics.append(
            {
                "category": category,
                "node_count": node_count,
                "connection_count": connection_count,
            }
        )

    return {
        "topics": topics,
        "total_categories": len(topics),
    }


@router.get("/stats")
async def get_memory_stats(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Get high-level statistics for memory overview bar."""
    graph = await get_memory_graph(db=db, user=user)
    return graph.get("stats", {"total_nodes": 0, "total_links": 0, "unlinked": 0})


class NoteIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    content: str = Field("", max_length=4000)
    category: str = Field("Notes", min_length=1, max_length=64)
    color: str = Field("#3B82F6", pattern=r"^#[0-9A-Fa-f]{6}$")
    size: int = Field(12, ge=4, le=30)


@router.post("/nodes", status_code=201)
async def create_memory_node(
    body: NoteIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)
) -> dict[str, Any]:
    """Save a note agents may use when it is relevant to a question."""
    node = MemoryNode(user_id=user.id, **body.model_dump())
    db.add(node)
    await db.commit()
    await db.refresh(node)
    return {
        "id": node.id, "title": node.title, "category": node.category, "color": node.color, "size": node.size,
        "content": node.content, "created_at": node.created_at.isoformat(), "updated_at": node.updated_at.isoformat(),
    }


@router.delete("/nodes/{node_id}", status_code=204, response_model=None)
async def delete_memory_node(
    node_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)
) -> None:
    """Forget one note for good."""
    node = await get_owned(db, MemoryNode, node_id, MemoryNode.user_id, user, "Note")
    await db.execute(delete(MemoryLink).where(or_(MemoryLink.source_id == node.id, MemoryLink.target_id == node.id)))
    await db.execute(delete(MemoryNode).where(MemoryNode.id == node.id))
    await db.commit()


@router.post("/links")
async def create_memory_link(
    body: dict,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Create a new memory link between nodes."""
    source_id = body.get("source_id")
    target_id = body.get("target_id")
    strength = body.get("strength", 1)
    label = body.get("label")

    if not source_id or not target_id:
        raise HTTPException(status_code=400, detail="source_id and target_id are required")

    owned = (
        await db.execute(
            select(func.count(MemoryNode.id)).where(
                MemoryNode.id.in_([source_id, target_id]), MemoryNode.user_id == user.id
            )
        )
    ).scalar() or 0
    if owned < len({source_id, target_id}):
        raise HTTPException(status_code=404, detail="Memory node not found")

    link = MemoryLink(
        source_id=source_id,
        target_id=target_id,
        strength=strength,
        label=label,
    )
    db.add(link)
    await db.commit()
    await db.refresh(link)

    return {
        "id": link.id,
        "source": link.source_id,
        "target": link.target_id,
        "strength": link.strength,
        "label": link.label,
    }
