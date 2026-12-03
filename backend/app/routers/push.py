"""Phone/browser push subscriptions for the signed-in user."""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user
from app.models import PushSubscription, User
from app.services import push

router = APIRouter(prefix="/api/push", tags=["push"])
MAX_DEVICES = 5


class Keys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=8, max_length=100)


class SubscribeIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    endpoint: str = Field(max_length=1000)
    keys: Keys


class UnsubscribeIn(BaseModel):
    endpoint: str = Field(max_length=1000)


class PushConfigOut(BaseModel):
    enabled: bool
    public_key: str | None


@router.get("/config", response_model=PushConfigOut)
def config(user: User = Depends(get_current_user)):
    on = push.enabled()
    return PushConfigOut(enabled=on, public_key=get_settings().vapid_public_key if on else None)


@router.post("/subscribe", status_code=status.HTTP_204_NO_CONTENT)
def subscribe(data: SubscribeIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not push.enabled():
        raise HTTPException(status.HTTP_409_CONFLICT, "Phone notifications are not switched on yet")
    if not push.allowed_endpoint(data.endpoint):
        raise HTTPException(422, "This is not a browser push address")
    sub = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == data.endpoint))
    if sub is None:
        sub = PushSubscription(endpoint=data.endpoint, user_id=user.id, p256dh="", auth="")
        db.add(sub)
    sub.user_id, sub.p256dh, sub.auth = user.id, data.keys.p256dh, data.keys.auth  # a shared device moves to the new user
    db.flush()
    ids = db.scalars(select(PushSubscription.id).where(PushSubscription.user_id == user.id)
                     .order_by(PushSubscription.id.desc())).all()
    if len(ids) > MAX_DEVICES:
        db.execute(delete(PushSubscription).where(PushSubscription.id.in_(ids[MAX_DEVICES:])))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/unsubscribe", status_code=status.HTTP_204_NO_CONTENT)
def unsubscribe(data: UnsubscribeIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.execute(delete(PushSubscription).where(PushSubscription.user_id == user.id,
                                              PushSubscription.endpoint == data.endpoint))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
