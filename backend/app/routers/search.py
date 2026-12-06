from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from ..ai import llm, search
from ..core.config import get_settings
from ..core.ratelimit import limiter
from ..db import get_db
from ..deps import audit, current_user, owned_case
from ..models import Chunk, Document, User
from ..schemas import AskIn

router = APIRouter(prefix="/api", tags=["search"])
settings = get_settings()


def _chunks(db: Session, user: User, case_id: int | None) -> list[dict]:
    q = (db.query(Chunk, Document.filename, Document.case_id, Document.doc_type)
         .join(Document, Chunk.document_id == Document.id)
         .filter(Chunk.owner_id == user.id))
    if case_id:
        owned_case(case_id, user, db)
        q = q.filter(Document.case_id == case_id)
    return [{"id": c.id, "document_id": c.document_id, "text": c.text, "filename": fn,
             "case_id": cid, "doc_type": dt} for c, fn, cid, dt in q.limit(5000).all()]


@router.get("/search")
@limiter.limit(settings.rate_limit_ai)
def search_documents(request: Request, q: str = Query(..., min_length=2, max_length=200),
                     case_id: int | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    hits = search.hybrid_search(q, _chunks(db, user, case_id), top_k=10)
    seen, results = set(), []
    for h in hits:  # one hit per document
        if h["document_id"] in seen:
            continue
        seen.add(h["document_id"])
        results.append({**h, "snippet": search.best_sentence(q, h["text"])})
    return {"query": q, "results": results}


@router.post("/ask")
@limiter.limit(settings.rate_limit_ai)
def ask(request: Request, body: AskIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Retrieval-augmented question answering over the user's documents, with citations."""
    passages = search.hybrid_search(body.question, _chunks(db, user, body.case_id), top_k=5)
    audit(db, request, user.id, "ai.ask", body.question)
    if not passages:
        return {"answer": "I couldn't find anything about that in your documents.", "citations": [],
                "mode": "none", "answerable": False}

    generated = llm.answer(body.question, passages)
    if generated:
        cited = [passages[i - 1] for i in generated["citations"] if 0 < i <= len(passages)] or passages[:1]
        return {"answer": generated["answer"], "answerable": generated["answerable"], "mode": settings.llm_model,
                "citations": [{"document_id": p["document_id"], "filename": p["filename"],
                               "snippet": search.best_sentence(body.question, p["text"])} for p in cited]}

    # Local fallback: extractive answer = best matching sentence from the top passages.
    top = [p for p in passages if p["bm25"] > 0 and p["score"] >= passages[0]["score"] * 0.8][:3] or passages[:1]
    answer = search.best_sentence(body.question, " ".join(p["text"] for p in top[:1]))
    return {"answer": answer, "answerable": True, "mode": "extractive",
            "citations": [{"document_id": p["document_id"], "filename": p["filename"],
                           "snippet": search.best_sentence(body.question, p["text"])} for p in top]}
