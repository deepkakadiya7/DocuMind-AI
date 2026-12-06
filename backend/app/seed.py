"""Seeds the shared demo workspace with sample documents (idempotent)."""
import hashlib
import logging
import uuid
from pathlib import Path

from .ai.pipeline import process_document
from .core.config import get_settings
from .core.security import hash_password
from .db import SessionLocal
from .models import Case, Document, User
from .services.storage import ALLOWED, write_file

log = logging.getLogger("documind.seed")
SAMPLES = Path(__file__).resolve().parents[2] / "samples"

CASES = [
    ("Vendor payment audit - Q4", "Verify invoices and receipts from Q4 vendors before releasing payment.", "high",
     ["invoice_acme.pdf", "invoice_mismatch.txt", "receipt_scan.png", "invoice_acme_resubmitted.txt"]),
    ("Office lease & NDA review", "Check contract clauses and parties before renewal.", "medium",
     ["service_agreement.docx", "nda_scan.png"]),
    ("Insurance claim #CLM-88231", "Hospital claim with supporting medical and police documents.", "high",
     ["medical_report.pdf", "insurance_claim.txt", "fir_report.txt"]),
    ("Mobile theft complaint (Hindi FIR)", "Hindi FIR scan, the complainant's ID photo and a recorded voice statement.", "low",
     ["hindi_fir_scan.png", "id_proof_photo.jpg", "victim_statement.ogg"]),
]


def seed_demo() -> None:
    settings = get_settings()
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == settings.demo_email).first()
        if user:
            return
        user = User(name="Demo Analyst", email=settings.demo_email, role="user",
                    password_hash=hash_password(settings.demo_password))
        db.add(user)
        db.commit()
        doc_ids = []
        for title, desc, priority, files in CASES:
            case = Case(owner_id=user.id, title=title, description=desc, priority=priority)
            db.add(case)
            db.commit()
            for name in files:
                src = SAMPLES / name
                if not src.is_file() or (src.suffix == ".ogg" and not settings.enable_whisper):
                    continue
                ext = src.suffix.lower()
                stored = f"{uuid.uuid4().hex}{ext}"
                data = src.read_bytes()
                write_file(stored, data)
                doc = Document(case_id=case.id, owner_id=user.id, filename=name, stored_name=stored,
                               mime_type=ALLOWED[ext], size_bytes=len(data),
                               sha256=hashlib.sha256(data).hexdigest())
                db.add(doc)
                db.commit()
                doc_ids.append(doc.id)
        for doc_id in doc_ids:
            process_document(doc_id)
        log.info("Seeded demo workspace with %d documents", len(doc_ids))
    finally:
        db.close()
