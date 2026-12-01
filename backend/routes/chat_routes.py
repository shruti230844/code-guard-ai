"""/api/chat — answers (JSON) and streamed answers (Server-Sent Events)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from backend.auth import current_user
from backend.repositories import get_target
from database.db import get_db
from rag.pipeline import answer_question, astream_answer

router = APIRouter(prefix="/api", tags=["chat"])


class Turn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(max_length=4000)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    history: list[Turn] = Field(default_factory=list, max_length=10)
    use_cache: bool = True
    repository: str | None = Field(default=None, max_length=200)  # owner/name; None = primary


class FeedbackRequest(BaseModel):
    query_id: int
    rating: int = Field(ge=-1, le=1)  # -1 bad, 0 neutral, 1 good
    comment: str | None = Field(default=None, max_length=1000)


def _history_text(turns: list[Turn]) -> str:
    return "\n".join(f"{t.role}: {t.content[:600]}" for t in turns[-6:])


@router.post("/chat")
async def chat(body: ChatRequest, _user: str | None = Depends(current_user)):
    return await answer_question(body.question, _history_text(body.history), body.use_cache, body.repository)


@router.post("/chat/stream")
async def chat_stream(body: ChatRequest, _user: str | None = Depends(current_user)):
    get_target(body.repository)  # unknown repository → 404 before the stream starts

    async def events() -> AsyncIterator[str]:
        try:
            async for event in astream_answer(
                body.question, _history_text(body.history), body.use_cache, body.repository
            ):
                yield f"event: {event['type']}\ndata: {json.dumps(event, default=str)}\n\n"
        except Exception as error:  # surface errors to the client instead of a broken stream
            yield f"event: error\ndata: {json.dumps({'type': 'error', 'message': str(error)[:300]})}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/feedback")
def feedback(body: FeedbackRequest, _user: str | None = Depends(current_user)):
    feedback_id = get_db().add_feedback(body.query_id, body.rating, body.comment)
    return {"id": feedback_id}
