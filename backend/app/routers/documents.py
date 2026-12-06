import hashlib
import uuid
from datetime import date, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import PlainTextResponse, Response
from sqlalchemy.orm import Session

from ..ai import entities as ner
from ..ai.pipeline import analyze_text, process_document
from ..core.config import get_settings
from ..core.ratelimit import limiter
from ..db import get_db
from ..deps import audit, current_user, non_demo_user, owned_case, owned_document
from ..models import Document, User
from ..schemas import AnalyzeTextIn, DocumentBrief, DocumentOut, NoteIn, ReviewIn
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


@router.post("/note", response_model=DocumentBrief, status_code=status.HTTP_202_ACCEPTED)
@limiter.limit(settings.rate_limit_upload)
def create_note(request: Request, body: NoteIn, background: BackgroundTasks, user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    """Save a dictated / typed case note (live speech-to-text in the browser) and run the AI pipeline on it."""
    owned_case(body.case_id, user, db)
    data = body.text.strip().encode()
    title = storage.safe_filename(body.title or f"Voice note {datetime.now():%d %b %Y %H-%M}")
    stored = f"note_{uuid.uuid4().hex}.txt"
    storage.write_file(stored, data)
    doc = Document(case_id=body.case_id, owner_id=user.id, filename=f"{title}.txt", stored_name=stored,
                   mime_type="text/plain", size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
    db.add(doc)
    db.commit()
    background.add_task(process_document, doc.id)
    events.publish(user.id, "document.queued", {"document_id": doc.id, "case_id": doc.case_id, "filename": doc.filename})
    audit(db, request, user.id, "document.note", f"{doc.id}: {doc.filename}")
    return doc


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
    data = _read(doc)
    audit(db, request, user.id, "document.download", f"{doc.id}")
    return Response(data, media_type=doc.mime_type,
                    headers={"Content-Disposition": f'attachment; filename="{doc.filename}"',
                             "Cache-Control": "private, no-store"})


def _read(doc: Document) -> bytes:
    try:
        return storage.read_file(doc.stored_name)
    except FileNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File missing") from None


IMAGE_MIME = {"image/png", "image/jpeg", "image/tiff", "image/webp", "image/bmp"}
AUDIO_MIME = {"audio/mpeg", "audio/wav", "audio/mp4", "audio/ogg", "audio/webm", "audio/flac"}


@router.get("/{doc_id}/protected")
def protected_copy(doc_id: int, request: Request, faces: bool = True, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    """Shareable copy: images get PII masked, faces blurred, a watermark and no metadata;
    audio gets spoken PII replaced by a tone."""
    from ..ai import media

    doc = owned_document(doc_id, user, db)
    if doc.status != "done":
        raise HTTPException(status.HTTP_409_CONFLICT, "Document is still processing")
    data = _read(doc)
    stem = doc.filename.rsplit(".", 1)[0]
    if doc.mime_type in IMAGE_MIME:
        boxes = (doc.media or {}).get("pii_boxes")
        if boxes is None:  # processed before media analysis existed: locate PII again
            from ..ai.text_extraction import _load_image, ocr_image
            boxes = media.pii_boxes(data, ocr_image(_load_image(data))[2], doc.pii or []) if doc.text else []
        out = media.protect_image(data, boxes, f"CONFIDENTIAL  {user.email}  {date.today()}", faces)
        audit(db, request, user.id, "document.protected_download", f"{doc.id}: image")
        return Response(out, media_type="image/jpeg", headers={
            "Content-Disposition": f'attachment; filename="{stem}_protected.jpg"', "Cache-Control": "private, no-store"})
    if doc.mime_type in AUDIO_MIME:
        info = doc.media or {}
        if info.get("kind") != "audio":
            raise HTTPException(status.HTTP_409_CONFLICT, "Recording has not been transcribed")
        with storage.plaintext_copy(doc.stored_name) as path:
            samples = media.decode_audio(str(path))
        out = media.protect_audio(samples, info.get("pii_spans") or [])
        audit(db, request, user.id, "document.protected_download", f"{doc.id}: audio")
        return Response(out, media_type="audio/wav", headers={
            "Content-Disposition": f'attachment; filename="{stem}_protected.wav"', "Cache-Control": "private, no-store"})
    raise HTTPException(status.HTTP_400_BAD_REQUEST, "Use /redacted for text documents")


@router.get("/{doc_id}/tamper-map")
def tamper_map(doc_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Double-compression heatmap (JPEG only): bright, boxed areas were added after the photo was taken."""
    import cv2

    from ..ai import media

    doc = owned_document(doc_id, user, db)
    if doc.mime_type != "image/jpeg":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Tamper analysis works on JPEG photos")
    heat, _ = media.tamper_scan(_read(doc))
    if heat is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "No earlier JPEG compression found to compare against")
    ok, buf = cv2.imencode(".png", heat)
    return Response(buf.tobytes(), media_type="image/png", headers={"Cache-Control": "private, no-store"})


@router.get("/{doc_id}/verify")
def verify_integrity(doc_id: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Chain of custody: re-hash the stored file and compare with the SHA-256 taken at upload."""
    doc = owned_document(doc_id, user, db)
    try:
        digest = hashlib.sha256(_read(doc)).hexdigest()
        intact = digest == doc.sha256
    except HTTPException:
        raise
    except Exception:  # authentication tag mismatch = file modified on disk
        digest, intact = None, False
    audit(db, request, user.id, "document.verify", f"{doc.id}: {'intact' if intact else 'MODIFIED'}")
    return {"intact": intact, "sha256_at_upload": doc.sha256, "sha256_now": digest,
            "encrypted_at_rest": storage.is_encrypted(doc.stored_name), "algorithm": "AES-256-GCM"}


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
