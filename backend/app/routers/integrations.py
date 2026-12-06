import hashlib
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import audit, current_user, non_demo_user
from ..models import ApiKey, User, Webhook
from ..services import webhooks

router = APIRouter(prefix="/api/integrations", tags=["integrations"])


class KeyIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)


class HookIn(BaseModel):
    url: str = Field(min_length=12, max_length=500)


@router.get("/keys")
def list_keys(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [{"id": k.id, "name": k.name, "prefix": k.prefix, "created_at": k.created_at, "last_used_at": k.last_used_at}
            for k in db.query(ApiKey).filter(ApiKey.user_id == user.id).order_by(ApiKey.id.desc())]


@router.post("/keys", status_code=status.HTTP_201_CREATED)
def create_key(body: KeyIn, request: Request, user: User = Depends(non_demo_user), db: Session = Depends(get_db)):
    if db.query(ApiKey).filter(ApiKey.user_id == user.id).count() >= 10:
        raise HTTPException(400, "Maximum 10 API keys")
    raw = "dm_" + secrets.token_urlsafe(32)
    key = ApiKey(user_id=user.id, name=body.name, prefix=raw[:10],
                 key_hash=hashlib.sha256(raw.encode()).hexdigest())
    db.add(key)
    db.commit()
    audit(db, request, user.id, "integration.key_create", body.name)
    return {"id": key.id, "name": key.name, "prefix": key.prefix, "key": raw,
            "note": "Copy this key now. It is not stored and cannot be shown again."}


@router.delete("/keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_key(key_id: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    key = db.query(ApiKey).filter(ApiKey.id == key_id, ApiKey.user_id == user.id).first()
    if not key:
        raise HTTPException(404, "Key not found")
    db.delete(key)
    db.commit()
    audit(db, request, user.id, "integration.key_revoke", key.name)


def _hook_out(h: Webhook, secret: bool = False) -> dict:
    out = {"id": h.id, "url": h.url, "active": h.active, "last_status": h.last_status,
           "last_delivery_at": h.last_delivery_at, "created_at": h.created_at}
    if secret:
        out["secret"] = h.secret
    return out


@router.get("/webhooks")
def list_hooks(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [_hook_out(h) for h in db.query(Webhook).filter(Webhook.user_id == user.id).order_by(Webhook.id.desc())]


@router.post("/webhooks", status_code=status.HTTP_201_CREATED)
def create_hook(body: HookIn, request: Request, user: User = Depends(non_demo_user), db: Session = Depends(get_db)):
    try:
        webhooks.vet_url(body.url)
    except webhooks.UnsafeURL as exc:
        raise HTTPException(400, str(exc))
    if db.query(Webhook).filter(Webhook.user_id == user.id).count() >= 5:
        raise HTTPException(400, "Maximum 5 webhooks")
    hook = Webhook(user_id=user.id, url=body.url, secret="whsec_" + secrets.token_urlsafe(24))
    db.add(hook)
    db.commit()
    audit(db, request, user.id, "integration.webhook_create", body.url)
    return {**_hook_out(hook, secret=True),
            "note": "Verify the X-DocuMind-Signature header: HMAC-SHA256 of the raw body with this secret."}


@router.post("/webhooks/{hook_id}/test")
def test_hook(hook_id: int, user: User = Depends(non_demo_user), db: Session = Depends(get_db)):
    hook = db.query(Webhook).filter(Webhook.id == hook_id, Webhook.user_id == user.id).first()
    if not hook:
        raise HTTPException(404, "Webhook not found")
    try:
        hook.last_status = f"HTTP {webhooks.deliver(hook.url, hook.secret, 'ping', {'message': 'Hello from DocuMind AI'})}"
    except Exception as exc:
        hook.last_status = f"error: {str(exc)[:100]}"
    db.commit()
    return _hook_out(hook)


@router.delete("/webhooks/{hook_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_hook(hook_id: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    hook = db.query(Webhook).filter(Webhook.id == hook_id, Webhook.user_id == user.id).first()
    if not hook:
        raise HTTPException(404, "Webhook not found")
    db.delete(hook)
    db.commit()
    audit(db, request, user.id, "integration.webhook_delete", hook.url)
