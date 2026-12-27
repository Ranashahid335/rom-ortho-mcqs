import uuid
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import desc, text
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.specialized import SpecializedAttempt, SpecializedModule
from app.utils.deps import UserRole, get_current_user

router = APIRouter(prefix="/api/r7", tags=["R7 Specialized Orthopaedic Modules"])

BUILT_IN_MODULES = [
    {
        "id": "builtin-rad-1", "mode": "RADIOLOGY",
        "title": "Distal Radius Intra-Articular Fracture (AP/Lateral)",
        "category": "Trauma", "difficulty": "Medium", "image_url": "",
        "reference_book": "Rockwood & Green's Fractures in Adults",
        "structured_payload": {
            "modality": "Plain Radiograph (AP & Lateral Wrist)",
            "prompts": [
                {"step": "1. Primary Diagnosis", "question": "Identify the fracture pattern involving dorsal comminution, >20° dorsal tilt, and intra-articular radiocarpal step-off >2 mm.", "expected": "Unstable intra-articular distal radius fracture (Colles-type / AO 23-C2)"},
                {"step": "2. Fracture Classification", "question": "Classify by Frykman and AO/OTA systems.", "expected": "Frykman VII/VIII (intra-articular radiocarpal + DRUJ with ulnar styloid); AO/OTA 23-C2"},
                {"step": "3. Definitive Management", "question": "State surgical indication and preferred fixation.", "expected": "ORIF via volar locking plate (modified Henry approach) to restore radial height (11-12 mm), inclination (22-23°), and volar tilt (11°)."}
            ]
        }
    },
    {
        "id": "builtin-scn-1", "mode": "SCENARIO",
        "title": "Elderly Fall with Groin Pain & Shortened Externally Rotated Limb",
        "category": "Adult Reconstruction & Hip", "difficulty": "Medium", "image_url": "",
        "reference_book": "Campbell's Operative Orthopaedics",
        "structured_payload": {
            "stages": [
                {"stage": "History", "prompt": "76-year-old community ambulator slips at home; immediate right groin pain and inability to bear weight. History of osteoporosis.", "question": "What key pre-injury functional and medical details govern surgical planning?", "answer": "Pre-injury ambulatory status, cognitive baseline, anticoagulation use, and cardiac/renal comorbidities."},
                {"stage": "Clinical Examination", "prompt": "Right lower limb is shortened by 2 cm and held in external rotation; severe pain on log-roll and axial loading.", "question": "What neurovascular and local checks are mandatory?", "answer": "Distal dorsalis pedis/posterior tibial pulses, sciatic/femoral nerve screen, skin integrity, and ruling out ipsilateral knee/shaft injury."},
                {"stage": "Investigations", "prompt": "AP pelvis with internal rotation traction view shows complete subcapital femoral neck disruption with full displacement.", "question": "How is this graded on Garden classification and what preoperative labs are needed?", "answer": "Garden Type IV (complete displacement, trabeculae realigned). CBC, INR, renal panel, ECG, chest X-ray."},
                {"stage": "Diagnosis", "prompt": "Displaced intracapsular femoral neck fracture (Garden IV) in a 76-year-old active patient.", "question": "Why is internal fixation avoided here?", "answer": "High risk of avascular necrosis (30-40%) and nonunion due to disruption of the retinacular vessels (medial femoral circumflex artery)."},
                {"stage": "Management", "prompt": "Patient is medically optimized within 24-36 hours.", "question": "What is the definitive surgical treatment?", "answer": "Cemented bipolar hemiarthroplasty or total hip arthroplasty (THA) if high functional demand/pre-existing acetabular arthritis."},
                {"stage": "Complications", "prompt": "Postoperative day 2 monitoring.", "question": "List top 3 early complications and prophylaxis.", "answer": "Dislocation (posterior precautions), DVT/PE (LMWH + mechanical prophylaxis), and periprosthetic infection/bone cement implantation syndrome."}
            ]
        }
    },
    {
        "id": "builtin-cls-1", "mode": "CLASSIFICATION",
        "title": "High-Yield Orthopaedic Classifications Drill (AO/OTA, Garden, Salter-Harris, Gustilo, Neer, Schatzker, Lauge-Hansen)",
        "category": "Core Orthopaedics", "difficulty": "Hard", "image_url": "",
        "reference_book": "Miller's Review of Orthopaedics",
        "structured_payload": {
            "systems": [
                {"system": "Garden (Femoral Neck)", "prompt": "Complete fracture without displacement; inferior cortical break with valgus impaction of trabeculae.", "answer": "Garden Type I (Incomplete/valgus impacted) vs Type II (Complete, nondisplaced)."},
                {"system": "Salter-Harris (Physis)", "prompt": "Fracture passes through metaphysis, physis, and epiphysis (intra-articular).", "answer": "Salter-Harris Type IV (e.g., lateral condyle humerus, Tillaux/triplane variant)."},
                {"system": "Gustilo-Anderson (Open Fracture)", "prompt": "Open tibial fracture with >10 cm wound, extensive periosteal stripping, adequate soft tissue coverage without flap.", "answer": "Gustilo-Anderson Type IIIA (IIIB requires flap coverage; IIIC requires vascular repair)."},
                {"system": "Neer (Proximal Humerus)", "prompt": "Displacement threshold defining a separate Neer 'part'.", "answer": ">1 cm translation or >45° angulation of any of the 4 segments (head, shaft, greater/lesser tuberosity)."},
                {"system": "Schatzker (Tibial Plateau)", "prompt": "Bicondylar tibial plateau fracture with metaphyseal-diaphyseal dissociation.", "answer": "Schatzker Type VI (highest risk of compartment syndrome and soft-tissue compromise)."},
                {"system": "Lauge-Hansen (Ankle)", "prompt": "Most common mechanism (~70-80%); starts with anterior inferior tibiofibular ligament (Chaput/Wagstaffe) injury.", "answer": "Supination-External Rotation (SER): Stage 1 AITFL -> Stage 2 spiral fibula -> Stage 3 PITFL/posterior malleolus -> Stage 4 medial malleolus/deltoid."},
                {"system": "AO/OTA Alphanumeric", "prompt": "Code 32-B2 represents which bone, segment, and morphology?", "answer": "3 = Femur, 2 = Diaphyseal shaft, B2 = Wedge fracture with intact bending wedge."}
            ]
        }
    },
    {
        "id": "builtin-srg-1", "mode": "SURGICAL",
        "title": "Posterior (Kocher-Langenbeck) & Anterior (Smith-Petersen) Hip Approaches",
        "category": "Surgical Anatomy & Approaches", "difficulty": "Medium", "image_url": "",
        "reference_book": "Hoppenfeld's Surgical Exposures in Orthopaedics",
        "structured_payload": {
            "blocks": [
                {"heading": "Internervous Plane", "detail": "Anterior (Smith-Petersen): Sartorius (Femoral n.) & Tensor Fasciae Latae (Superior Gluteal n.) superficially; Rectus Femoris (Femoral n.) & Gluteus Medius (Superior Gluteal n.) deeply. Posterior (Kocher-Langenbeck): Splits Gluteus Maximus (Inferior Gluteal n.) — no true internervous plane."},
                {"heading": "Key Operative Steps", "detail": "Posterior: Lateral decubitus -> curved incision centered over greater trochanter -> split fascia lata & gluteus maximus -> identify & protect sciatic nerve -> tag & detach short external rotators (piriformis, gemelli, obturator internus) 1 cm from insertion (preserving quadratus femoris to protect MFCA) -> T-capsulotomy."},
                {"heading": "Implants & Positioning", "detail": "Cup anteversion 15° ± 10°, inclination 40° ± 10° (Lewinnek safe zone); femoral stem anteversion 10-15°."},
                {"heading": "Structures at Risk & Complications", "detail": "Sciatic nerve (peroneal division most vulnerable; keep hip extended and knee flexed during retraction), Inferior gluteal artery, Medial femoral circumflex artery (AVN risk if quadratus femoris violated)."},
                {"heading": "Postoperative Protocol", "detail": "Immediate weight-bearing as tolerated (cemented/press-fit stable), posterior hip precautions (avoid flexion >90°, adduction past midline, internal rotation) for 6 weeks, mechanical + chemical VTE prophylaxis."}
            ]
        }
    }
]

class ModuleIn(BaseModel):
    mode: str
    title: str
    category: str = "General Orthopaedics"
    difficulty: str = "Medium"
    image_url: str = ""
    structured_payload: Dict[str, Any]
    reference_book: str = ""

class AttemptIn(BaseModel):
    module_id: Optional[str] = None
    mode: str
    score: int = 0
    total_steps: int = 1
    responses: Dict[str, Any] = {}

@router.get("/modules")
def list_modules(mode: Optional[str] = Query(None), db: Session = Depends(get_db), user=Depends(get_current_user)):
    items = [m for m in BUILT_IN_MODULES if not mode or m["mode"] == mode.upper()]
    try:
        rows = db.query(SpecializedModule).filter(SpecializedModule.is_published == True).all()
        for r in rows:
            if not mode or r.mode.upper() == mode.upper():
                items.append({
                    "id": r.id, "mode": r.mode, "title": r.title, "category": r.category,
                    "difficulty": r.difficulty, "image_url": r.image_url,
                    "reference_book": r.reference_book, "structured_payload": r.structured_payload
                })
    except Exception:
        db.rollback()
    # Also enrich Radiology mode with image-bearing MCQs from existing bank
    if not mode or mode.upper() == "RADIOLOGY":
        try:
            img_mcqs = db.execute(text(
                "SELECT id, question_text, options, correct_option, explanation, question_image_url, reference "
                "FROM mcqs WHERE COALESCE(TRIM(question_image_url), '') <> '' LIMIT 10"
            )).mappings().all()
            for q in img_mcqs:
                items.append({
                    "id": f"mcq-rad-{q['id']}", "mode": "RADIOLOGY",
                    "title": f"Image Case: {q['question_text'][:85]}...",
                    "category": "Radiology Bank", "difficulty": "Board",
                    "image_url": q["question_image_url"],
                    "reference_book": q["reference"] or "Standard Orthopaedic Reference",
                    "structured_payload": {
                        "modality": "Clinical / Radiological Image",
                        "prompts": [
                            {"step": "1. Diagnosis & Interpretation", "question": q["question_text"], "expected": f"Correct Option {q['correct_option']}: {(q['options'] or {}).get(q['correct_option'], '')}"},
                            {"step": "2. Classification & Management Rationale", "question": "Review key imaging features, classification, and definitive treatment.", "expected": q["explanation"] or "Verify against textbook."}
                        ]
                    }
                })
        except Exception:
            db.rollback()
    return items

@router.post("/modules")
def create_module(payload: ModuleIn, db: Session = Depends(get_db), user=Depends(get_current_user)):
    role = getattr(user, "role", None)
    r_val = role.value if hasattr(role, "value") else str(role)
    if r_val not in (UserRole.SUPER_ADMIN.value, UserRole.AUTHORIZED_EDITOR.value, "SUPER_ADMIN", "AUTHORIZED_EDITOR"):
        raise HTTPException(403, "Editor or Super Admin role required")
    mod = SpecializedModule(
        mode=payload.mode.upper(), title=payload.title, category=payload.category,
        difficulty=payload.difficulty, image_url=payload.image_url,
        structured_payload=payload.structured_payload, reference_book=payload.reference_book,
        created_by=str(getattr(user, "id", ""))
    )
    db.add(mod)
    db.commit()
    return {"id": mod.id}

@router.post("/attempts/sync")
def sync_attempts(items: List[AttemptIn], db: Session = Depends(get_db), user=Depends(get_current_user)):
    uid = str(getattr(user, "id", ""))
    saved = 0
    for it in items:
        db.add(SpecializedAttempt(
            user_id=uid, module_id=it.module_id, mode=it.mode.upper(),
            score=it.score, total_steps=it.total_steps, responses=it.responses
        ))
        saved += 1
    db.commit()
    return {"synced": saved}
