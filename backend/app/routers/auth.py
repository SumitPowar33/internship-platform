from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import User
from app.ratelimit import login_limiter, signup_limiter
from app.schemas.auth import LoginIn, RegisterIn, TokenOut, UserOut
from app.security import DUMMY_HASH, create_access_token, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(data: RegisterIn, request: Request, db: Session = Depends(get_db)) -> User:
    ip = request.client.host if request.client else "unknown"
    if signup_limiter.is_blocked(ip, "*"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many sign-ups from this network. Try again later.")
    if db.scalar(select(User.id).where(User.email == data.email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "This email is already registered")
    user = User(
        name=data.name,
        email=data.email,
        password_hash=hash_password(data.password),
        role="student",  # mentors and admins are created by an admin, never by sign-up
        dob=data.dob,
        guardian_email=data.guardian_email,
        guardian_consent=data.guardian_consent,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # two sign-ups with the same email at once
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "This email is already registered") from None
    db.refresh(user)
    signup_limiter.record_failure(ip, "*")  # counts successful sign-ups per IP
    return user


@router.post("/login", response_model=TokenOut)
def login(data: LoginIn, request: Request, db: Session = Depends(get_db)) -> TokenOut:
    ip = request.client.host if request.client else "unknown"
    if login_limiter.is_blocked(ip, data.email):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many failed attempts. Try again in 15 minutes.",
        )
    user = db.scalar(select(User).where(User.email == data.email))
    ok = verify_password(user.password_hash if user else DUMMY_HASH, data.password)
    if not (user and ok and user.is_active):
        login_limiter.record_failure(ip, data.email)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")
    login_limiter.reset(ip, data.email)
    return TokenOut(access_token=create_access_token(user.id, user.role), user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    return user
