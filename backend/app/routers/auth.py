from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.ratelimit import limiter
from ..core.security import create_access_token, hash_password, verify_password
from ..db import get_db
from ..deps import audit, current_user
from ..models import User
from ..schemas import LoginIn, RegisterIn, TokenOut, UserOut

router = APIRouter(prefix="/api/auth", tags=["auth"])
settings = get_settings()
# Constant-time dummy hash so login timing does not reveal whether an email exists.
_DUMMY_HASH = hash_password("timing-equaliser-123")


@router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
@limiter.limit(settings.rate_limit_auth)
def register(request: Request, body: RegisterIn, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.query(User).filter(func.lower(User.email) == email).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    # On a public demo deployment nobody becomes admin by signing up first.
    is_first = not settings.demo_mode and db.query(User).count() == 0
    role = "admin" if is_first or email in settings.admin_email_set else "user"
    user = User(name=body.name, email=email, password_hash=hash_password(body.password), role=role)
    db.add(user)
    db.commit()
    audit(db, request, user.id, "auth.register", email)
    return TokenOut(access_token=create_access_token(user.id, user.role), user=UserOut.model_validate(user))


@router.post("/login", response_model=TokenOut)
@limiter.limit(settings.rate_limit_auth)
def login(request: Request, body: LoginIn, db: Session = Depends(get_db)):
    user = db.query(User).filter(func.lower(User.email) == body.email.lower()).first()
    ok = verify_password(body.password, user.password_hash if user else _DUMMY_HASH)
    if not user or not ok or not user.is_active:
        audit(db, request, user.id if user else None, "auth.login_failed", body.email.lower())
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    audit(db, request, user.id, "auth.login", user.email)
    return TokenOut(access_token=create_access_token(user.id, user.role), user=UserOut.model_validate(user))


@router.post("/demo", response_model=TokenOut)
@limiter.limit(settings.rate_limit_auth)
def demo_login(request: Request, db: Session = Depends(get_db)):
    """One-click sign-in to the read-mostly demo workspace seeded at startup."""
    if not settings.demo_mode:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Demo mode disabled")
    user = db.query(User).filter(User.email == settings.demo_email).first()
    if not user:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Demo workspace is not ready yet")
    audit(db, request, user.id, "auth.demo_login")
    return TokenOut(access_token=create_access_token(user.id, user.role), user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user
