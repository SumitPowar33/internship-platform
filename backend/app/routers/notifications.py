"""In-app notifications with a live stream.

The stream uses Server-Sent Events and the normal `Authorization: Bearer` header, so the web app
reads it with fetch() streaming (browser EventSource cannot send headers, and tokens must not go
in URLs where they end up in logs).
"""

import asyncio
import json
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db import SessionLocal, get_db
from app.deps import get_current_user
from app.models import Notification, User
from app.services.notify import ensure_week_unlock_notices

router = APIRouter(prefix="/api/notifications", tags=["notifications"])

POLL_SECONDS = 3.0
HEARTBEAT_SECONDS = 15.0
STREAM_MAX_SECONDS = 15 * 60


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    title: str
    body: str
    link: str
    is_read: bool
    created_at: datetime


class NotificationListOut(BaseModel):
    unread_count: int
    items: list[NotificationOut]


def _unread(db: Session, user_id: int) -> int:
    return db.scalar(select(func.count()).select_from(Notification)
                     .where(Notification.user_id == user_id, Notification.is_read.is_(False)))


@router.get("", response_model=NotificationListOut)
def list_notifications(
    unread_only: bool = False,
    limit: int = Query(default=30, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_week_unlock_notices(db, user)
    db.commit()
    stmt = select(Notification).where(Notification.user_id == user.id).order_by(Notification.id.desc()).limit(limit)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    return NotificationListOut(unread_count=_unread(db, user.id), items=db.scalars(stmt).all())


@router.post("/{notification_id}/read", status_code=status.HTTP_204_NO_CONTENT)
def mark_read(notification_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = db.get(Notification, notification_id)
    if n is None or n.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Notification not found")
    n.is_read = True
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/read-all", status_code=status.HTTP_204_NO_CONTENT)
def mark_all_read(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.execute(update(Notification).where(Notification.user_id == user.id, Notification.is_read.is_(False))
               .values(is_read=True))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _snapshot(user_id: int, after_id: int) -> tuple[int, int, list[dict]]:
    """Unread count, newest id, and this user's notifications newer than after_id."""
    with SessionLocal() as db:
        user = db.get(User, user_id)
        if user is not None:
            ensure_week_unlock_notices(db, user)
            db.commit()
        rows = db.scalars(
            select(Notification).where(Notification.user_id == user_id, Notification.id > after_id)
            .order_by(Notification.id).limit(20)
        ).all()
        newest = max([after_id] + [n.id for n in rows])
        items = [NotificationOut.model_validate(n).model_dump(mode="json") for n in rows]
        return _unread(db, user_id), newest, items


async def notification_events(user_id: int, request: Request, snapshot=_snapshot):
    loop = asyncio.get_running_loop()
    started = last_beat = loop.time()
    last_seen, last_unread, first = 0, None, True
    while loop.time() - started < STREAM_MAX_SECONDS:
        if await request.is_disconnected():
            break
        unread, newest, items = await run_in_threadpool(snapshot, user_id, last_seen)
        if first:
            items, first = [], False  # the page already loaded the list; only push what is new
        if items or unread != last_unread:
            last_seen, last_unread = newest, unread
            yield f"event: notifications\ndata: {json.dumps({'unread_count': unread, 'new': items})}\n\n"
        elif loop.time() - last_beat >= HEARTBEAT_SECONDS:
            last_beat = loop.time()
            yield ": keep-alive\n\n"
        await asyncio.sleep(POLL_SECONDS)


@router.get("/stream")
def stream(request: Request, user: User = Depends(get_current_user)):
    return StreamingResponse(
        notification_events(user.id, request, _snapshot),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
