from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse, PlainTextResponse
from sqlalchemy.orm import Session

from ..ai import entities as ner
from ..ai.pipeline import analyze_text, process_document
from ..core.config import get_settings
from ..core.ratelimit import limiter
from ..db import get_db
from ..deps import audit, current_user, non_demo_user, owned_case, owned_document
from ..models import Document, User
from ..schemas import AnalyzeTextIn, DocumentBrief, DocumentOut, ReviewIn
from ..services import events, storage

router = APIRouter(prefix="/api/documents", tags=["documents"])
settings = get_settings()


@router.post("", response_model=list[DocumentBrief], status_code=status.HTTP_202_ACCEPTED)
@limiter.limit(settings.rate_limit_upload)
async def upload(request: Request, background: BackgroundTasks, case_id: int = Form(...),
                 files: list[UploadFile] = File(...), user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    """Upload up to 10 files; each is processed asynchronously. Poll GET /api/documents/{id}."""
    owned_case(case_id, user, db)
    if len(files) > 10:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Maximum 10 files per upload")
    created = []
    for f in files:
        meta = await storage.save_upload(f)
        duplicate = db.query(Document).filter(Document.case_id == case_id, Document.sha256 == meta["sha256"]).first()
        if duplicate:
            storage.delete_file(meta["stored_name"])
            created.append(duplicate)
            continue
        doc = Document(case_id=case_id, owner_id=user.id, **meta)
        db.add(doc)
        db.commit()
        background.add_task(process_document, doc.id)
        events.publish(user.id, "document.queued", {"document_id": doc.id, "case_id": case_id, "filename": doc.filename})
        created.append(doc)
        audit(db, request, user.id, "document.upload", f"{doc.id}: {doc.filename}")
    return [DocumentBrief.model_validate(d) for d in created]


@router.get("", response_model=list[DocumentBrief])
def list_documents(doc_type: str | None = None, compliance: str | None = None,
                   limit: int = Query(100, le=500), user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = db.query(Document).filter(Document.owner_id == user.id)
    if doc_type:
        q = q.filter(Document.doc_type == doc_type)
    if compliance:
        q = q.filter(Document.compliance_status == compliance)
    return q.order_by(Document.created_at.desc()).limit(limit).all()


@router.get("/{doc_id}", response_model=DocumentOut)
def get_document(doc_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return owned_document(doc_id, user, db)


@router.get("/{doc_id}/redacted", response_class=PlainTextResponse)
def redacted_text(doc_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    doc = owned_document(doc_id, user, db)
    return ner.redact(doc.text, doc.entities or [])


@router.get("/{doc_id}/file")
def download_file(doc_id: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    doc = owned_document(doc_id, user, db)
    path = settings.storage_dir / doc.stored_name
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File missing")
    audit(db, request, user.id, "document.download", f"{doc.id}")
    return FileResponse(path, media_type=doc.mime_type, filename=doc.filename)


@router.put("/{doc_id}/review", response_model=DocumentOut)
def review(doc_id: int, body: ReviewIn, request: Request, user: User = Depends(current_user),
           db: Session = Depends(get_db)):
    """Human-in-the-loop correction: edited fields get confidence 1.0 and compliance is re-run."""
    from ..ai import compliance as rules

    doc = owned_document(doc_id, user, db)
    fields = [dict(f) for f in (doc.fields or [])]
    by_key = {f["key"]: f for f in fields}
    changed = []
    for edit in body.fields:
        f = by_key.get(edit.key)
        if f and f["value"] != edit.value:
            changed.append(edit.key)
            f.update(value=edit.value.strip(), confidence=1.0, source="human")
            if f.get("normalized") is not None or edit.key.endswith("date"):
                from ..ai.fields import normalize_date, normalize_money
                f["normalized"] = normalize_date(edit.value) or normalize_money(edit.value.replace("₹", "").strip())
    doc.fields = fields
    doc.compliance_status, doc.compliance, doc.risk_score = rules.evaluate(
        doc.doc_type or "other", fields, doc.entities or [], doc.text, doc.ocr_confidence)
    doc.reviewed = body.reviewed
    db.commit()
    audit(db, request, user.id, "document.review", f"{doc.id}: changed {changed}")
    return doc


@router.post("/{doc_id}/reprocess", response_model=DocumentBrief, status_code=status.HTTP_202_ACCEPTED)
def reprocess(doc_id: int, background: BackgroundTasks, request: Request,
              user: User = Depends(current_user), db: Session = Depends(get_db)):
    doc = owned_document(doc_id, user, db)
    doc.status = "queued"
    db.commit()
    background.add_task(process_document, doc.id)
    audit(db, request, user.id, "document.reprocess", str(doc.id))
    return doc


@router.delete("/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(doc_id: int, request: Request, user: User = Depends(non_demo_user), db: Session = Depends(get_db)):
    doc = owned_document(doc_id, user, db)
    storage.delete_file(doc.stored_name)
    db.delete(doc)
    db.commit()
    audit(db, request, user.id, "document.delete", str(doc_id))


@router.post("/analyze-text", tags=["ai"])
@limiter.limit(settings.rate_limit_ai)
def analyze_raw_text(request: Request, body: AnalyzeTextIn, user: User = Depends(current_user)):
    """Run the AI pipeline on pasted text without storing anything (playground)."""
    return analyze_text(body.text)
