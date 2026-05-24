import uuid

from fastapi import Request
from sqlalchemy.orm import Session

from app.models import AuditLog


def client_ip(request: Request | None) -> str | None:
    if request is None:
        return None
    # Caddy sets X-Forwarded-For; take the first hop.
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else None


def log_action(
    db: Session,
    *,
    action: str,
    actor_id: uuid.UUID | None = None,
    organization_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    request: Request | None = None,
    detail: str | None = None,
) -> None:
    """Append an audit record. Caller is responsible for committing the session."""
    db.add(
        AuditLog(
            action=action,
            actor_id=actor_id,
            organization_id=organization_id,
            target_type=target_type,
            target_id=target_id,
            ip=client_ip(request),
            detail=detail,
        )
    )
