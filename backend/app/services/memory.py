"""What agents remember about a user: relevant recall, and learning from finished exchanges."""
from __future__ import annotations

import logging
import re

from sqlalchemy import delete, select

from app.core.db import SessionLocal
from app.models import MemoryLink, MemoryNode

log = logging.getLogger("memory")

SEARCH_LAST = 400  # newest notes considered per question
MAX_AUTO_NOTES = 200  # automatic "Conversations" notes kept per user
_STOP = set("the a an and or of to in on for is are was were be it this that with as at by from i you we they my your "
            "me do does did can could will would should what how why when who which "
            "ka ke ki ko se me mein hai hain ho kya aur ye wo is us par ne tha thi the kar karo".split())


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", text.lower()) if len(w) > 2 and w not in _STOP}


async def recall(user_id: str, question: str, limit: int = 6) -> list[MemoryNode]:
    """This user's notes that share words with the question; newest first on ties.

    Notes about something else are left out: unrelated context makes answers worse.
    """
    q = _words(question)
    if not q:
        return []
    async with SessionLocal() as db:
        rows = (await db.execute(
            select(MemoryNode).where(MemoryNode.user_id == user_id)
            .order_by(MemoryNode.created_at.desc()).limit(SEARCH_LAST)
        )).scalars().all()
    scored = []
    for age, n in enumerate(rows):
        title, body = _words(n.title), _words(n.content or "")
        score = 2 * len(q & title) + len(q & body)
        if score:
            scored.append((-score, age, n))
    return [n for _, _, n in sorted(scored, key=lambda s: s[:2])[:limit]]


async def learn(user_id: str, question: str, answer: str) -> None:
    """Keep a short note of a finished exchange, linked to the most related earlier note."""
    question, answer = question.strip(), answer.strip()
    if len(_words(question)) < 2 or len(answer) < 20:
        return
    try:
        related = await recall(user_id, question, limit=1)
        async with SessionLocal() as db:
            node = MemoryNode(user_id=user_id, title=question[:50], category="Conversations", color="#00D35A", size=13,
                              content=f"Topic: {question[:200]}\nInsight: {answer[:250]}")
            db.add(node)
            await db.flush()
            if related:
                db.add(MemoryLink(source_id=related[0].id, target_id=node.id, strength=2, label="related"))
            old = (await db.execute(
                select(MemoryNode.id).where(MemoryNode.user_id == user_id, MemoryNode.category == "Conversations")
                .order_by(MemoryNode.created_at.desc()).offset(MAX_AUTO_NOTES)
            )).scalars().all()
            if old:
                await db.execute(delete(MemoryLink).where(MemoryLink.source_id.in_(old) | MemoryLink.target_id.in_(old)))
                await db.execute(delete(MemoryNode).where(MemoryNode.id.in_(old)))
            await db.commit()
    except Exception:  # memory is a bonus: never break a chat over it
        log.exception("could not save a memory note")
