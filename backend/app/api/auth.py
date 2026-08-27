import uuid

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import log_action
from app.core.deps import get_current_user
from app.core.ratelimit import limiter
from app.core.security import (
    REFRESH,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.database import get_db
from app.models import Organization, User, UserRole
from app.schemas.auth import LoginRequest, RefreshRequest, RegisterRequest, TokenResponse
from app.schemas.user import UserOut

router = APIRouter()


def _tokens(user: User) -> TokenResponse:
    return TokenResponse(
        access_token=create_access_token(user.id, user.organization_id, user.role.value),
        refresh_token=create_refresh_token(user.id),
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("5/minute")
def register(
    request: Request, response: Response, payload: RegisterRequest, db: Session = Depends(get_db)
) -> TokenResponse:
    email = payload.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    org = Organization(name=payload.organization_name)
    db.add(org)
    db.flush()

    # The first user of a newly-created organization is its admin.
    user = User(
        organization_id=org.id,
        email=email,
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name,
        role=UserRole.admin,
    )
    db.add(user)
    db.flush()
    log_action(
        db,
        action="register",
        actor_id=user.id,
        organization_id=org.id,
        target_type="user",
        target_id=str(user.id),
        request=request,
    )
    db.commit()
    db.refresh(user)
    return _tokens(user)


@router.post("/login", response_model=TokenResponse)
@limiter.limit("10/minute")
def login(
    request: Request, response: Response, payload: LoginRequest, db: Session = Depends(get_db)
) -> TokenResponse:
    email = payload.email.lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not verify_password(payload.password, user.hashed_password) or not user.is_active:
        log_action(
            db,
            action="login_failed",
            actor_id=user.id if user else None,
            organization_id=user.organization_id if user else None,
            request=request,
            detail=email,
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    log_action(db, action="login", actor_id=user.id, organization_id=user.organization_id, request=request)
    db.commit()
    return _tokens(user)


@router.post("/refresh", response_model=TokenResponse)
@limiter.limit("30/minute")
def refresh(
    request: Request, response: Response, payload: RefreshRequest, db: Session = Depends(get_db)
) -> TokenResponse:
    invalid = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")
    try:
        data = decode_token(payload.refresh_token)
    except jwt.PyJWTError:
        raise invalid
    if data.get("type") != REFRESH:
        raise invalid
    try:
        user_id = uuid.UUID(data.get("sub", ""))
    except (ValueError, TypeError):
        raise invalid

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise invalid
    log_action(db, action="token_refresh", actor_id=user.id, organization_id=user.organization_id, request=request)
    db.commit()
    return _tokens(user)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    return user
