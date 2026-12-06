from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import admin_user, audit
from ..models import AuditLog, Document, User
from ..schemas import UserOut

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/users", response_model=list[UserOut])
def users(_: User = Depends(admin_user), db: Session = Depends(get_db)):
    return db.query(User).order_by(User.created_at.desc()).all()


@router.patch("/users/{user_id}")
def set_active(user_id: int, request: Request, active: bool, admin: User = Depends(admin_user),
               db: Session = Depends(get_db)):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(404, "User not found")
    if target.id == admin.id:
        raise HTTPException(400, "You cannot deactivate yourself")
    target.is_active = active
    db.commit()
    audit(db, request, admin.id, "admin.user_status", f"{user_id} active={active}")
    return {"id": target.id, "is_active": target.is_active}


@router.get("/audit")
def audit_log(limit: int = Query(200, le=1000), action: str | None = None,
              _: User = Depends(admin_user), db: Session = Depends(get_db)):
    q = db.query(AuditLog)
    if action:
        q = q.filter(AuditLog.action.startswith(action))
    rows = q.order_by(AuditLog.created_at.desc()).limit(limit).all()
    return [{"id": r.id, "user_id": r.user_id, "action": r.action, "detail": r.detail, "ip": r.ip,
             "at": r.created_at} for r in rows]


@router.get("/system")
def system(_: User = Depends(admin_user), db: Session = Depends(get_db)):
    return {"users": db.query(User).count(), "documents": db.query(Document).count(),
            "failed": db.query(Document).filter(Document.status == "failed").count()}
