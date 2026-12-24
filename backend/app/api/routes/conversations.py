"""Saved chats for the signed-in user (the sidebar's Chats tab).

    GET    /api/conversations          newest first: id, title, updated_at
    GET    /api/conversations/{id}     one chat with its messages (sources + cited numbers)
    PATCH  /api/conversations/{id}     rename: {"title": "..."}
    DELETE /api/conversations/{id}     delete the chat and its messages

All require a valid sign-in token (401 otherwise). A chat that isn't yours is
indistinguishable from one that doesn't exist (404): RLS hides it.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator

from app.auth import User, require_user
from app.history import ChatStore
from app.services import get_chat_store

router = APIRouter(prefix="/conversations", tags=["conversations"])

NOT_FOUND = "Chat not found."
DB_DOWN = "Saved chats are unavailable right now. Try again shortly."


class ConversationOut(BaseModel):
    id: UUID
    title: str
    updated_at: datetime


class MessageOut(BaseModel):
    role: str
    content: str
    sources: list[dict]
    cited: list[int]
    created_at: datetime | None


class ConversationDetail(ConversationOut):
    created_at: datetime
    messages: list[MessageOut]


class Rename(BaseModel):
    title: str = Field(min_length=1, max_length=120)

    @field_validator("title")
    @classmethod
    def tidy(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("title must not be blank")
        return value


async def _db(func, *args):
    """Run a blocking store call off the event loop; database trouble becomes a 503."""
    try:
        return await run_in_threadpool(func, *args)
    except psycopg.Error as exc:
        raise HTTPException(503, DB_DOWN) from exc


@router.get("", response_model=list[ConversationOut])
async def list_conversations(
    user: User = Depends(require_user), store: ChatStore = Depends(get_chat_store)
):
    return await _db(store.list, user)


@router.get("/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(
    conversation_id: UUID,
    user: User = Depends(require_user),
    store: ChatStore = Depends(get_chat_store),
):
    conversation = await _db(store.get, user, conversation_id)
    if conversation is None:
        raise HTTPException(404, NOT_FOUND)
    return conversation


@router.patch("/{conversation_id}", response_model=ConversationOut)
async def rename_conversation(
    conversation_id: UUID,
    body: Rename,
    user: User = Depends(require_user),
    store: ChatStore = Depends(get_chat_store),
):
    renamed = await _db(store.rename, user, conversation_id, body.title)
    if renamed is None:
        raise HTTPException(404, NOT_FOUND)
    return renamed


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: UUID,
    user: User = Depends(require_user),
    store: ChatStore = Depends(get_chat_store),
) -> Response:
    if not await _db(store.delete, user, conversation_id):
        raise HTTPException(404, NOT_FOUND)
    return Response(status_code=204)
