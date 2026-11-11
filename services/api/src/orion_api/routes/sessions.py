"""API routes for interactive developer sessions and conversation messages."""

import asyncio
import contextlib
import json
from collections.abc import AsyncGenerator
from datetime import datetime
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from orion_api.auth.dependencies import get_current_user
from orion_api.db.models import Message, Session, User
from orion_api.db.session import get_db
from orion_api.services.sandbox_service import get_sandbox_service
from orion_orchestrator.agent_runtime import get_agent_runtime
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/v1/sessions", tags=["sessions"])


class CreateSessionRequest(BaseModel):
    title: str = Field(default="New Session", max_length=255)
    workspace_id: str | None = None
    repo_id: str | None = None
    model: str = Field(default="claude-3-5-sonnet-latest", max_length=100)
    mode: str = Field(default="autonomous", max_length=50)
    permission_profile: str = Field(default="standard", max_length=50)
    initial_prompt: str | None = None


class UpdateSessionRequest(BaseModel):
    title: str | None = None
    mode: str | None = None
    status: str | None = None


class CreateMessageRequest(BaseModel):
    content: str = Field(..., min_length=1)
    role: str = Field(default="user")


class SessionResponse(BaseModel):
    id: str
    workspace_id: str
    repo_id: str | None
    user_id: str | None
    title: str
    model: str
    mode: str
    permission_profile: str
    status: str
    sandbox_id: str | None
    created_at: datetime
    updated_at: datetime


class MessageResponse(BaseModel):
    id: str
    session_id: str
    role: str
    content: str
    reasoning_content: str | None = None
    tool_call_json: dict[str, Any] | None = None
    verification_json: dict[str, Any] | None = None
    created_at: datetime


@router.get("", response_model=list[SessionResponse])
async def list_sessions(
    repo_id: str | None = None,
    search: str | None = None,
    limit: int = Query(50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[SessionResponse]:
    """Lists conversation sessions ordered by most recently updated."""
    query = select(Session).order_by(desc(Session.updated_at)).limit(limit)
    if repo_id:
        query = query.where(Session.repo_id == repo_id)
    if search:
        query = query.where(Session.title.ilike(f"%{search}%"))

    result = await db.execute(query)
    sessions = result.scalars().all()
    return [
        SessionResponse(
            id=s.id,
            workspace_id=s.workspace_id,
            repo_id=s.repo_id,
            user_id=s.user_id,
            title=s.title,
            model=s.model,
            mode=s.mode,
            permission_profile=s.permission_profile,
            status=s.status,
            sandbox_id=s.sandbox_id,
            created_at=s.created_at,
            updated_at=s.updated_at,
        )
        for s in sessions
    ]


@router.post("", response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
async def create_session(
    body: CreateSessionRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SessionResponse:
    """Creates a new interactive engineering pairing session and sets up sandbox."""
    session_id = str(uuid4())
    ws_id = body.workspace_id or "default-workspace"

    # Initialize sandbox
    sandbox_service = get_sandbox_service()
    sandbox_id = await sandbox_service.ensure_session_sandbox(session_id)

    title = body.title
    if title == "New Session" and body.initial_prompt:
        # Create a descriptive title from first ~40 characters of prompt
        first_line = body.initial_prompt.strip().split("\n")[0][:45]
        title = first_line or "New Session"

    session = Session(
        id=session_id,
        workspace_id=ws_id,
        repo_id=body.repo_id,
        user_id=user.id,
        title=title,
        model=body.model,
        mode=body.mode,
        permission_profile=body.permission_profile,
        status="active",
        sandbox_id=sandbox_id,
    )
    db.add(session)
    await db.flush()

    # If initial prompt was supplied, store user message and generate initial agent plan
    if body.initial_prompt:
        user_msg = Message(
            id=str(uuid4()),
            session_id=session_id,
            role="user",
            content=body.initial_prompt,
        )
        db.add(user_msg)

        # Initial agent greeting & planning response
        agent_reasoning = f"Analyzing objective: '{body.initial_prompt[:100]}...'\nInspecting workspace files and checking test suite status."
        agent_content = (
            f"I have initialized an isolated workspace sandbox (`{sandbox_id}`) for this task.\n\n"
            f"**Objective:** {body.initial_prompt}\n\n"
            f"I am ready to inspect files, execute sandbox terminal commands, or propose verified code edits. How would you like to proceed?"
        )
        agent_msg = Message(
            id=str(uuid4()),
            session_id=session_id,
            role="assistant",
            content=agent_content,
            reasoning_content=agent_reasoning,
            tool_call_json={
                "tool": "sandbox.checkout",
                "status": "ok",
                "arguments": {"sandbox_id": sandbox_id},
            },
        )
        db.add(agent_msg)

    await db.commit()
    await db.refresh(session)

    return SessionResponse(
        id=session.id,
        workspace_id=session.workspace_id,
        repo_id=session.repo_id,
        user_id=session.user_id,
        title=session.title,
        model=session.model,
        mode=session.mode,
        permission_profile=session.permission_profile,
        status=session.status,
        sandbox_id=session.sandbox_id,
        created_at=session.created_at,
        updated_at=session.updated_at,
    )


@router.get("/{session_id}", response_model=SessionResponse)
async def get_session(
    session_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SessionResponse:
    """Retrieves session details."""
    result = await db.execute(select(Session).where(Session.id == session_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    return SessionResponse(
        id=session.id,
        workspace_id=session.workspace_id,
        repo_id=session.repo_id,
        user_id=session.user_id,
        title=session.title,
        model=session.model,
        mode=session.mode,
        permission_profile=session.permission_profile,
        status=session.status,
        sandbox_id=session.sandbox_id,
        created_at=session.created_at,
        updated_at=session.updated_at,
    )


@router.patch("/{session_id}", response_model=SessionResponse)
async def update_session(
    session_id: str,
    body: UpdateSessionRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SessionResponse:
    """Updates session metadata."""
    result = await db.execute(select(Session).where(Session.id == session_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    if body.title is not None:
        session.title = body.title
    if body.mode is not None:
        session.mode = body.mode
    if body.status is not None:
        session.status = body.status
    session.updated_at = datetime.utcnow()

    await db.commit()
    await db.refresh(session)

    return SessionResponse(
        id=session.id,
        workspace_id=session.workspace_id,
        repo_id=session.repo_id,
        user_id=session.user_id,
        title=session.title,
        model=session.model,
        mode=session.mode,
        permission_profile=session.permission_profile,
        status=session.status,
        sandbox_id=session.sandbox_id,
        created_at=session.created_at,
        updated_at=session.updated_at,
    )


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(
    session_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    """Deletes session and associated messages."""
    result = await db.execute(select(Session).where(Session.id == session_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    # Clean up sandbox
    if session.sandbox_id:
        sandbox_service = get_sandbox_service()
        with contextlib.suppress(Exception):
            await sandbox_service.adapter.destroy(session.sandbox_id)

    await db.delete(session)
    await db.commit()


@router.get("/{session_id}/messages", response_model=list[MessageResponse])
async def get_messages(
    session_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[MessageResponse]:
    """Retrieves chronological message history for a session."""
    result = await db.execute(
        select(Message).where(Message.session_id == session_id).order_by(Message.created_at.asc())
    )
    messages = result.scalars().all()
    return [
        MessageResponse(
            id=m.id,
            session_id=m.session_id,
            role=m.role,
            content=m.content,
            reasoning_content=m.reasoning_content,
            tool_call_json=m.tool_call_json,
            verification_json=m.verification_json,
            created_at=m.created_at,
        )
        for m in messages
    ]


@router.post("/{session_id}/messages", response_model=MessageResponse, status_code=status.HTTP_201_CREATED)
async def post_message(
    session_id: str,
    body: CreateMessageRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> MessageResponse:
    """Posts a user message and triggers an intelligent assistant response."""
    result = await db.execute(select(Session).where(Session.id == session_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    user_msg = Message(
        id=str(uuid4()),
        session_id=session_id,
        role=body.role,
        content=body.content,
    )
    db.add(user_msg)
    session.updated_at = datetime.utcnow()
    await db.flush()

    # Fetch recent message history for agent context
    prior_result = await db.execute(
        select(Message).where(Message.session_id == session_id).order_by(Message.created_at.asc())
    )
    prior_messages = prior_result.scalars().all()
    history = [{"role": m.role, "content": m.content} for m in prior_messages if m.id != user_msg.id]

    # Execute multi-turn agent reasoning and sandbox tools
    runtime = get_agent_runtime()
    turn_res = await runtime.run_turn(
        session_id=session_id,
        user_prompt=body.content,
        history=history,
        model=session.model,
        repo_ref=session.repo_id,
        mode=session.mode,
    )

    primary_tool = turn_res.tool_calls[0] if turn_res.tool_calls else None

    assistant_msg = Message(
        id=str(uuid4()),
        session_id=session_id,
        role="assistant",
        content=turn_res.content,
        reasoning_content=turn_res.reasoning,
        tool_call_json=primary_tool,
        verification_json=turn_res.verification,
    )
    db.add(assistant_msg)
    await db.commit()
    await db.refresh(assistant_msg)

    return MessageResponse(
        id=assistant_msg.id,
        session_id=assistant_msg.session_id,
        role=assistant_msg.role,
        content=assistant_msg.content,
        reasoning_content=assistant_msg.reasoning_content,
        tool_call_json=assistant_msg.tool_call_json,
        verification_json=assistant_msg.verification_json,
        created_at=assistant_msg.created_at,
    )


@router.get("/{session_id}/stream")
async def stream_session(
    session_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> StreamingResponse:
    """Server-Sent Events (SSE) stream for interactive session progress."""

    async def event_generator() -> AsyncGenerator[str, None]:
        yield f"event: connected\ndata: {json.dumps({'session_id': session_id, 'status': 'connected'})}\n\n"
        # Heartbeat ping
        for _ in range(5):
            await asyncio.sleep(2)
            yield f"event: ping\ndata: {json.dumps({'time': datetime.utcnow().isoformat()})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )
