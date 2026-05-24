import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import log_action
from app.core.deps import require_admin
from app.core.security import hash_password
from app.database import get_db
from app.models import User
from app.schemas.user import UserActiveUpdate, UserCreate, UserOut, UserRoleUpdate

router = APIRouter()


def _get_org_user(db: Session, admin: User, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id)
    if user is None or user.organization_id != admin.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return user


@router.get("", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db), admin: User = Depends(require_admin)) -> list[User]:
    return list(
        db.scalars(
            select(User)
            .where(User.organization_id == admin.organization_id)
            .order_by(User.created_at)
        ).all()
    )


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    request: Request,
    payload: UserCreate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> User:
    email = payload.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")
    user = User(
        organization_id=admin.organization_id,
        email=email,
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name,
        role=payload.role,
    )
    db.add(user)
    db.flush()
    log_action(
        db,
        action="user_create",
        actor_id=admin.id,
        organization_id=admin.organization_id,
        target_type="user",
        target_id=str(user.id),
        request=request,
    )
    db.commit()
    db.refresh(user)
    return user


@router.patch("/{user_id}/role", response_model=UserOut)
def update_role(
    user_id: uuid.UUID,
    payload: UserRoleUpdate,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> User:
    user = _get_org_user(db, admin, user_id)
    user.role = payload.role
    log_action(
        db,
        action="user_role_update",
        actor_id=admin.id,
        organization_id=admin.organization_id,
        target_type="user",
        target_id=str(user.id),
        request=request,
        detail=payload.role.value,
    )
    db.commit()
    db.refresh(user)
    return user


@router.patch("/{user_id}/active", response_model=UserOut)
def update_active(
    user_id: uuid.UUID,
    payload: UserActiveUpdate,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> User:
    if user_id == admin.id and not payload.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot deactivate yourself")
    user = _get_org_user(db, admin, user_id)
    user.is_active = payload.is_active
    log_action(
        db,
        action="user_active_update",
        actor_id=admin.id,
        organization_id=admin.organization_id,
        target_type="user",
        target_id=str(user.id),
        request=request,
        detail=str(payload.is_active),
    )
    db.commit()
    db.refresh(user)
    return user
