from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import audit, current_user, non_demo_user, owned_case
from ..models import Case, Document, User
from ..schemas import CaseIn, CaseOut, CaseUpdate
from ..services import reports, storage

router = APIRouter(prefix="/api/cases", tags=["cases"])


def _out(case: Case) -> CaseOut:
    out = CaseOut.model_validate(case)
    out.document_count = len(case.documents)
    out.flagged_count = sum(1 for d in case.documents if d.compliance_status in {"WARN", "FAIL"})
    return out


@router.get("", response_model=list[CaseOut])
def list_cases(q: str | None = Query(None, max_length=100), status_: str | None = Query(None, alias="status"),
               user: User = Depends(current_user), db: Session = Depends(get_db)):
    query = db.query(Case).filter(Case.owner_id == user.id)
    if q:
        query = query.filter(func.lower(Case.title).contains(q.lower()))
    if status_:
        query = query.filter(Case.status == status_)
    return [_out(c) for c in query.order_by(Case.created_at.desc()).all()]


@router.post("", response_model=CaseOut, status_code=status.HTTP_201_CREATED)
def create_case(body: CaseIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    case = Case(owner_id=user.id, **body.model_dump())
    db.add(case)
    db.commit()
    audit(db, request, user.id, "case.create", case.title)
    return _out(case)


@router.get("/{case_id}", response_model=CaseOut)
def get_case(case_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _out(owned_case(case_id, user, db))


@router.patch("/{case_id}", response_model=CaseOut)
def update_case(case_id: int, body: CaseUpdate, request: Request,
                user: User = Depends(current_user), db: Session = Depends(get_db)):
    case = owned_case(case_id, user, db)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(case, k, v)
    db.commit()
    audit(db, request, user.id, "case.update", f"{case.id}: {body.model_dump(exclude_none=True)}")
    return _out(case)


@router.delete("/{case_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_case(case_id: int, request: Request, user: User = Depends(non_demo_user), db: Session = Depends(get_db)):
    case = owned_case(case_id, user, db)
    for d in case.documents:
        storage.delete_file(d.stored_name)
    db.delete(case)
    db.commit()
    audit(db, request, user.id, "case.delete", str(case_id))


@router.get("/{case_id}/export")
def export_case(case_id: int, request: Request, fmt: str = Query("pdf", pattern="^(pdf|csv|json)$"),
                user: User = Depends(current_user), db: Session = Depends(get_db)):
    case = owned_case(case_id, user, db)
    builders = {"pdf": (reports.case_pdf, "application/pdf"), "csv": (reports.case_csv, "text/csv"),
                "json": (reports.case_json, "application/json")}
    build, media = builders[fmt]
    audit(db, request, user.id, "case.export", f"{case.id} as {fmt}")
    return Response(build(case), media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="case-{case.id}.{fmt}"'})


@router.get("/{case_id}/documents")
def case_documents(case_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from ..schemas import DocumentBrief
    owned_case(case_id, user, db)
    docs = db.query(Document).filter(Document.case_id == case_id).order_by(Document.created_at.desc()).all()
    return [DocumentBrief.model_validate(d) for d in docs]


@router.get("/{case_id}/intelligence")
def case_intelligence(case_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Cross-document analysis: linked entities, consistency checks and a unified timeline."""
    from ..ai import case_intel
    case = owned_case(case_id, user, db)
    return case_intel.analyze(case.documents)
