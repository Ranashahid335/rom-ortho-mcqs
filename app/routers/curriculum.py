import csv
import io
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.curriculum import ClinicalCompetencyLog, CurriculumDocument, McqCurriculumTag
from app.models.entities import User
from app.utils.audit import log_audit
from app.utils.deps import get_current_user, require_editor_or_admin

router = APIRouter(prefix="/api/inc2", tags=["Increment 2 Curriculum & Competency"])

PROGRAMS = [
    {"code": "FCPS", "name": "CPSP FCPS Orthopaedic Surgery", "authority": "College of Physicians & Surgeons Pakistan"},
    {"code": "UHS", "name": "UHS MS / MD Orthopaedics", "authority": "University of Health Sciences Lahore"},
    {"code": "FMU", "name": "FMU Postgraduate Orthopaedics", "authority": "Faisalabad Medical University"},
]

class DocumentIn(BaseModel):
    program: str
    title: str
    version_label: str = ""
    verification_status: str = "VERIFIED_OFFICIAL_PDF"
    source_note: str = ""

class TagIn(BaseModel):
    mcq_id: str
    program: str
    module_code: str = ""
    topic_label: str = ""

class CompetencyIn(BaseModel):
    program: str = "FCPS-II"
    assessment_type: str
    case_title: str
    anatomical_region: str = "General Orthopaedics"
    supervision_level: str = "Performed under supervision"
    supervisor_name: str = ""
    reflection_notes: str = ""
    logged_date: str

@router.get("/pathways")
def get_pathways(db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    docs = db.scalars(select(CurriculumDocument).order_by(CurriculumDocument.created_at.desc())).all()
    tag_counts = dict(
        db.execute(select(McqCurriculumTag.program, func.count(McqCurriculumTag.id)).group_by(McqCurriculumTag.program)).all()
    )
    out = []
    for p in PROGRAMS:
        p_docs = [
            {
                "id": d.id, "title": d.title, "version_label": d.version_label,
                "verification_status": d.verification_status, "source_note": d.source_note,
            }
            for d in docs if d.program.upper() == p["code"]
        ]
        out.append({
            **p,
            "tagged_mcqs_count": int(tag_counts.get(p["code"], 0)),
            "official_documents": p_docs,
            "has_verified_syllabus": any(d["verification_status"] == "VERIFIED_OFFICIAL_PDF" for d in p_docs),
        })
    return out

@router.post("/documents")
def register_curriculum_document(
    payload: DocumentIn,
    db: Session = Depends(get_db),
    editor: User = Depends(require_editor_or_admin),
):
    doc = CurriculumDocument(
        program=payload.program.strip().upper(),
        title=payload.title.strip(),
        version_label=payload.version_label.strip(),
        verification_status=payload.verification_status.strip(),
        source_note=payload.source_note.strip(),
        uploaded_by=str(editor.id),
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    log_audit(db, action="curriculum_doc_registered", actor=editor, target_type="curriculum_document", target_id=doc.id, details={"program": doc.program, "title": doc.title})
    return {"id": doc.id}

@router.post("/tags")
def tag_mcq_pathway(
    payload: TagIn,
    db: Session = Depends(get_db),
    editor: User = Depends(require_editor_or_admin),
):
    prog = payload.program.strip().upper()
    existing = db.scalars(
        select(McqCurriculumTag).where(
            McqCurriculumTag.mcq_id == payload.mcq_id.strip(),
            McqCurriculumTag.program == prog,
            McqCurriculumTag.module_code == payload.module_code.strip(),
        )
    ).first()
    if existing:
        existing.topic_label = payload.topic_label.strip()
        db.commit()
        return {"id": existing.id, "updated": True}
    tag = McqCurriculumTag(
        mcq_id=payload.mcq_id.strip(),
        program=prog,
        module_code=payload.module_code.strip(),
        topic_label=payload.topic_label.strip(),
        tagged_by=str(editor.id),
    )
    db.add(tag)
    db.commit()
    return {"id": tag.id, "updated": False}

@router.get("/competencies")
def list_my_competencies(
    program: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    uid = str(user.id)
    stmt = select(ClinicalCompetencyLog).where(ClinicalCompetencyLog.user_id == uid)
    if program:
        stmt = stmt.where(ClinicalCompetencyLog.program == program.strip().upper())
    rows = db.scalars(stmt.order_by(ClinicalCompetencyLog.logged_date.desc(), ClinicalCompetencyLog.created_at.desc())).all()
    by_type: dict[str, int] = {}
    items = []
    for r in rows:
        by_type[r.assessment_type] = by_type.get(r.assessment_type, 0) + 1
        items.append({
            "id": r.id, "program": r.program, "assessment_type": r.assessment_type,
            "case_title": r.case_title, "anatomical_region": r.anatomical_region,
            "supervision_level": r.supervision_level, "supervisor_name": r.supervisor_name,
            "reflection_notes": r.reflection_notes, "logged_date": r.logged_date,
        })
    return {
        "disclaimer": "Personal Educational Portfolio & Practice Log — Not an official CPSP e-Logbook, UHS, or FMU submission record.",
        "total_logged": len(items),
        "by_type": by_type,
        "items": items,
    }

@router.post("/competencies")
def add_competency_log(
    payload: CompetencyIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    row = ClinicalCompetencyLog(
        user_id=str(user.id),
        program=payload.program.strip().upper(),
        assessment_type=payload.assessment_type.strip(),
        case_title=payload.case_title.strip(),
        anatomical_region=payload.anatomical_region.strip(),
        supervision_level=payload.supervision_level.strip(),
        supervisor_name=payload.supervisor_name.strip(),
        reflection_notes=payload.reflection_notes.strip(),
        logged_date=payload.logged_date.strip(),
    )
    db.add(row)
    db.commit()
    return {"id": row.id}

@router.get("/competencies/export")
def export_my_competencies(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    uid = str(user.id)
    rows = db.scalars(
        select(ClinicalCompetencyLog).where(ClinicalCompetencyLog.user_id == uid).order_by(ClinicalCompetencyLog.logged_date.desc())
    ).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Date", "Program", "Assessment Type", "Case / Procedure", "Region", "Supervision", "Supervisor", "Notes"])
    for r in rows:
        w.writerow([r.logged_date, r.program, r.assessment_type, r.case_title, r.anatomical_region, r.supervision_level, r.supervisor_name, r.reflection_notes])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=rom_educational_competency_log.csv"})
