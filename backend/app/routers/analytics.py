from collections import Counter
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..ai.classifier import DOC_TYPES
from ..db import get_db
from ..deps import current_user
from ..models import AuditLog, Case, Document, User

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/overview")
def overview(user: User = Depends(current_user), db: Session = Depends(get_db)):
    docs = db.query(Document).filter(Document.owner_id == user.id).all()
    done = [d for d in docs if d.status == "done"]
    by_type = Counter(d.doc_type or "other" for d in done)
    by_status = Counter(d.compliance_status for d in done if d.compliance_status)
    pii_counter = Counter(e["label"] for d in done for e in (d.pii or []))
    timings = [d.step_timings.get("total") for d in done if d.step_timings and d.step_timings.get("total")]
    field_conf = [f["confidence"] for d in done for f in (d.fields or []) if f.get("value")]

    today = datetime.now(timezone.utc).date()
    per_day = Counter(d.created_at.date() if d.created_at.tzinfo else d.created_at.date() for d in docs)
    timeline = [{"date": (today - timedelta(days=i)).isoformat(),
                 "documents": per_day.get(today - timedelta(days=i), 0)} for i in range(13, -1, -1)]

    recent = (db.query(AuditLog).filter(AuditLog.user_id == user.id)
              .order_by(AuditLog.created_at.desc()).limit(8).all())
    return {
        "totals": {
            "cases": db.query(Case).filter(Case.owner_id == user.id).count(),
            "documents": len(docs),
            "processed": len(done),
            "flagged": sum(1 for d in done if d.compliance_status in {"WARN", "FAIL"}),
            "pii_documents": sum(1 for d in done if d.pii),
            "reviewed": sum(1 for d in done if d.reviewed),
            "avg_processing_ms": round(sum(timings) / len(timings), 1) if timings else None,
            "avg_field_confidence": round(sum(field_conf) / len(field_conf), 3) if field_conf else None,
            "avg_risk": round(sum(d.risk_score or 0 for d in done) / len(done), 1) if done else None,
        },
        "by_type": [{"type": k, "label": DOC_TYPES.get(k, {}).get("label", "Other"), "count": v}
                    for k, v in by_type.most_common()],
        "by_compliance": [{"status": k, "count": v} for k, v in by_status.items()],
        "pii": [{"label": k, "count": v} for k, v in pii_counter.most_common()],
        "timeline": timeline,
        "high_risk": [{"id": d.id, "filename": d.filename, "risk_score": d.risk_score, "case_id": d.case_id,
                       "compliance_status": d.compliance_status}
                      for d in sorted(done, key=lambda d: -(d.risk_score or 0))[:5]],
        "recent_activity": [{"action": a.action, "detail": a.detail, "at": a.created_at} for a in recent],
    }


@router.get("/deadlines")
def deadlines(days: int = 60, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Upcoming and overdue dates pulled from extracted fields (invoice due dates, ID expiry, ...)."""
    from datetime import date
    keys = {"due_date": "Payment due", "expiry": "Document expires"}
    today = date.today()
    out = []
    for d in db.query(Document).filter(Document.owner_id == user.id, Document.status == "done").all():
        for f in d.fields or []:
            n = f.get("normalized")
            if f["key"] in keys and isinstance(n, str):
                try:
                    due = date.fromisoformat(n)
                except ValueError:
                    continue
                delta = (due - today).days
                if delta <= days:
                    amount = next((x["value"] for x in d.fields if x["key"] == "total" and x["value"]), None)
                    out.append({"document_id": d.id, "case_id": d.case_id, "filename": d.filename,
                                "kind": keys[f["key"]], "date": n, "days_left": delta, "amount": amount,
                                "overdue": delta < 0})
    return sorted(out, key=lambda x: x["date"])
