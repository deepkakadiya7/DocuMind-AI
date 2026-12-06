import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .core.security import decode_token
from .db import get_db
from .models import AuditLog, Case, Document, User

bearer = HTTPBearer(auto_error=False)


def _api_key_user(raw: str, db: Session) -> User | None:
    import hashlib
    from datetime import datetime, timezone

    from .models import ApiKey
    key = db.query(ApiKey).filter(ApiKey.key_hash == hashlib.sha256(raw.encode()).hexdigest()).first()
    if not key:
        return None
    key.last_used_at = datetime.now(timezone.utc)
    db.commit()
    return db.get(User, key.user_id)


def current_user(request: Request, creds: HTTPAuthorizationCredentials | None = Depends(bearer),
                 db: Session = Depends(get_db)) -> User:
    """Accepts a JWT (`Authorization: Bearer <jwt>`) or an API key (`X-API-Key: dm_...` or Bearer dm_...)."""
    unauthorized = HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated",
                                 headers={"WWW-Authenticate": "Bearer"})
    raw_key = request.headers.get("X-API-Key") or (creds.credentials if creds and creds.credentials.startswith("dm_") else None)
    if raw_key:
        user = _api_key_user(raw_key, db)
        if not user or not user.is_active:
            raise unauthorized
        return user
    if not creds:
        raise unauthorized
    try:
        payload = decode_token(creds.credentials)
        user = db.get(User, int(payload["sub"]))
    except (jwt.PyJWTError, ValueError, KeyError):
        raise unauthorized
    if not user or not user.is_active:
        raise unauthorized
    return user


def admin_user(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin only")
    return user


def owned_case(case_id: int, user: User, db: Session) -> Case:
    case = db.get(Case, case_id)
    # 404 (not 403) so that ids of other users' cases are not revealed.
    if not case or (case.owner_id != user.id and user.role != "admin"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    return case


def owned_document(doc_id: int, user: User, db: Session) -> Document:
    doc = db.get(Document, doc_id)
    if not doc or (doc.owner_id != user.id and user.role != "admin"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    return doc


def audit(db: Session, request: Request | None, user_id: int | None, action: str, detail: str = "") -> None:
    ip = request.client.host if request and request.client else None
    db.add(AuditLog(user_id=user_id, action=action, detail=detail[:1000], ip=ip))
    db.commit()
    if user_id:
        from .services import events
        events.publish(user_id, "activity", {"action": action, "detail": detail[:200]})


def non_demo_user(user: User = Depends(current_user)) -> User:
    """The shared demo workspace can upload and review, but cannot delete anything."""
    from .core.config import get_settings
    if user.email == get_settings().demo_email:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Deleting is disabled in the shared demo workspace")
    return user
