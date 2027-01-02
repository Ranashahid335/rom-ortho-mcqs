"""Idempotent seed data for orthopaedic categories, starter MCQs, and optional Super Admin."""

from __future__ import annotations

import logging
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.entities import (
    Category,
    DifficultyLevel,
    MCQ,
    McqSource,
    McqSourceSection,
    McqStatus,
    User,
    UserRole,
)
from app.utils.security import hash_password

logger = logging.getLogger("rom.seed")

SOURCE_SECTIONS = {
    "Orthobullets": [
        "Trauma",
        "Spine",
        "Shoulder & Elbow",
        "Knee & Sports",
        "Pediatrics",
        "Recon",
        "Hand",
        "Foot & Ankle",
        "Pathology",
        "Basic Science",
        "Anatomy",
    ],
    "AAOS": [
        "Spine",
        "Hand and Wrist",
        "Total Joint Preservation and Arthroplasty",
        "Basic Science",
        "Shoulder and Elbow",
        "Trauma",
        "Foot and Ankle",
        "Sports Medicine",
        "Pediatrics",
        "Oncology",
    ],
}


def seed_source_references(db: Session) -> None:
    """Create baseline sources/sections without overwriting administrator edits."""
    source_codes = {"Orthobullets": "ORTHOBULLETS", "AAOS": "AAOS"}
    for source_name, section_names in SOURCE_SECTIONS.items():
        source = db.scalar(select(McqSource).where(McqSource.name == source_name))
        if source is None:
            source = McqSource(
                name=source_name,
                code=source_codes[source_name],
                description=f"Orthopaedic educational reference: {source_name}.",
                is_active=True,
            )
            db.add(source)
            db.flush()
        existing_names = set(
            db.scalars(
                select(McqSourceSection.name).where(McqSourceSection.source_id == source.id)
            ).all()
        )
        for index, section_name in enumerate(section_names, start=1):
            if section_name not in existing_names:
                db.add(
                    McqSourceSection(
                        source_id=source.id,
                        name=section_name,
                        sort_order=index,
                        is_active=True,
                    )
                )
    db.commit()

# Fifteen foundational categories; R2 also adds General Orthopaedics.
ORTHO_CATEGORIES = [
    {
        "name": "Basic Science & Biomechanics",
        "slug": "basic-science-biomechanics",
        "short_code": "BSC",
        "description": "Bone biology, cartilage physiology, biomaterials, stress-strain curves, and fracture healing.",
    },
    {
        "name": "Upper Limb & Shoulder",
        "slug": "upper-limb-shoulder",
        "short_code": "SHL",
        "description": "Rotator cuff, shoulder instability, clavicle, scapula, humerus, and elbow pathology.",
    },
    {
        "name": "Hand & Wrist",
        "slug": "hand-wrist",
        "short_code": "HND",
        "description": "Distal radius, scaphoid, carpal instability, flexor/extensor tendons, nerve compressions, and Dupuytren disease.",
    },
    {
        "name": "Lower Limb – Hip & Pelvis",
        "slug": "lower-limb-hip-pelvis",
        "short_code": "HIP",
        "description": "Femoral neck/intertrochanteric fractures, pelvic ring, acetabulum, AVN, FAI, and hip anatomy.",
    },
    {
        "name": "Lower Limb – Knee",
        "slug": "lower-limb-knee",
        "short_code": "KNE",
        "description": "Menisci, cruciate and collateral ligaments, patellofemoral disorders, osteotomy, and cartilage.",
    },
    {
        "name": "Foot & Ankle",
        "slug": "foot-ankle",
        "short_code": "FNA",
        "description": "Ankle fractures, talus, calcaneus, Lisfranc, Achilles tendon, hallux valgus, and flatfoot.",
    },
    {
        "name": "Spine & Spinal Disorders",
        "slug": "spine-spinal-disorders",
        "short_code": "SPN",
        "description": "Cervical/lumbar disc disease, spinal stenosis, spondylolisthesis, deformity, and spinal trauma.",
    },
    {
        "name": "Paediatric Orthopaedics",
        "slug": "paediatric-orthopaedics",
        "short_code": "PED",
        "description": "DDH, Perthes, SCFE, clubfoot, Salter-Harris physeal injuries, and supracondylar humerus fractures.",
    },
    {
        "name": "Orthopaedic Trauma & Fractures",
        "slug": "orthopaedic-trauma-fractures",
        "short_code": "TRM",
        "description": "Polytrauma, open fractures, compartment syndrome, damage control orthopaedics, and nonunion.",
    },
    {
        "name": "Orthopaedic Oncology & Tumors",
        "slug": "orthopaedic-oncology-tumors",
        "short_code": "ONC",
        "description": "Benign and malignant bone/soft-tissue tumors, staging, biopsy principles, and metastatic bone disease.",
    },
    {
        "name": "Sports Medicine & Arthroscopy",
        "slug": "sports-medicine-arthroscopy",
        "short_code": "SPT",
        "description": "ACL/PCL reconstruction, labral tears, arthroscopic portals, stress fractures, and return-to-play.",
    },
    {
        "name": "Arthroplasty & Joint Reconstruction",
        "slug": "arthroplasty-joint-reconstruction",
        "short_code": "ARP",
        "description": "Total hip/knee/shoulder arthroplasty, bearing surfaces, loosening, alignment, and periprosthetic fractures.",
    },
    {
        "name": "Infections, Bone & Joint Sepsis",
        "slug": "infections-bone-joint-sepsis",
        "short_code": "INF",
        "description": "Septic arthritis, acute/chronic osteomyelitis, necrotizing fasciitis, and prosthetic joint infection.",
    },
    {
        "name": "Metabolic Bone Disease & Rheumatology",
        "slug": "metabolic-bone-disease-rheumatology",
        "short_code": "MET",
        "description": "Osteoporosis, osteomalacia, rickets, Paget disease, hyperparathyroidism, gout, and inflammatory arthritis.",
    },
    {
        "name": "Imaging, Physical Exam & Rehab",
        "slug": "imaging-physical-exam-rehab",
        "short_code": "IMG",
        "description": "Special orthopaedic clinical tests, MRI/CT/radiographic angles, EMG/NCS, gait analysis, and orthotics.",
    },
]

# R2 core specialty coverage maps to existing categories wherever possible.
# This only inserts a category if no equivalent existing category is present.
CORE_SPECIALTIES = [
    ("Trauma", "orthopaedic-trauma-fractures", "TRM", "Trauma and fracture care."),
    ("Paediatric Orthopaedics", "paediatric-orthopaedics", "PED", "Orthopaedics for children and adolescents."),
    ("Spine", "spine-spinal-disorders", "SPN", "Spinal disorders and surgery."),
    ("Arthroplasty", "arthroplasty-joint-reconstruction", "ARP", "Joint replacement and reconstruction."),
    ("Sports Medicine", "sports-medicine-arthroscopy", "SPT", "Sports injuries and arthroscopy."),
    ("Musculoskeletal Oncology", "orthopaedic-oncology-tumors", "ONC", "Musculoskeletal tumors and oncology."),
    ("Hand Surgery", "hand-wrist", "HND", "Hand and wrist surgery."),
    ("Foot and Ankle", "foot-ankle", "FNA", "Foot and ankle surgery."),
    ("Basic Sciences", "basic-science-biomechanics", "BSC", "Orthopaedic basic science and biomechanics."),
    ("General Orthopaedics", "general-orthopaedics", "GEN", "Cross-specialty orthopaedic practice."),
]

# 30 high-yield starter MCQs (2 per category)
STARTER_MCQS = [
    # 1. Basic Science & Biomechanics
    {
        "slug": "basic-science-biomechanics",
        "question_text": "Primary (direct) bone healing without visible callus formation requires which of the following biomechanical conditions?",
        "options": {
            "A": "Interfragmentary strain between 2% and 10%",
            "B": "Absolute stability with interfragmentary strain less than 2%",
            "C": "Relative stability with intramedullary nailing",
            "D": "Micromotion of 1–2 mm across the fracture gap",
        },
        "correct_option": "B",
        "explanation": "Primary (osteonal/Haversian) bone healing occurs only with anatomic reduction and absolute stability (interfragmentary strain < 2%), allowing cutting cones to cross the fracture site directly without external callus.",
        "reference": "Perren's Strain Theory — Miller's Review of Orthopaedics",
        "difficulty": DifficultyLevel.EASY,
    },
    {
        "slug": "basic-science-biomechanics",
        "question_text": "Which collagen type predominates in normal hyaline articular cartilage and provides its tensile strength?",
        "options": {
            "A": "Type I collagen",
            "B": "Type II collagen",
            "C": "Type III collagen",
            "D": "Type X collagen",
        },
        "correct_option": "B",
        "explanation": "Type II collagen accounts for ~90–95% of the collagen in hyaline articular cartilage, providing shear and tensile resistance. Type I is in bone/tendon/fibrocartilage, Type III in early healing callus, and Type X in the hypertrophic zone of the physis.",
        "reference": "Miller's Review — Basic Science",
        "difficulty": DifficultyLevel.EASY,
    },
    # 2. Upper Limb & Shoulder
    {
        "slug": "upper-limb-shoulder",
        "question_text": "A 24-year-old rugby player sustains an anterior glenohumeral dislocation. Which lesion represents avulsion of the anterior-inferior glenoid labrum together with the anterior band of the IGHL?",
        "options": {
            "A": "Hill-Sachs lesion",
            "B": "Bankart lesion",
            "C": "SLAP type II lesion",
            "D": "HAGL lesion",
        },
        "correct_option": "B",
        "explanation": "A Bankart lesion is an avulsion of the anteroinferior glenoid labrum and attached anterior band of the inferior glenohumeral ligament (IGHL) from the glenoid rim. Hill-Sachs is the posterolateral humeral head impaction fracture.",
        "reference": "Rockwood & Green's Fractures in Adults",
        "difficulty": DifficultyLevel.EASY,
    },
    {
        "slug": "upper-limb-shoulder",
        "question_text": "During a posterior (Kocher-Langenbeck / posterior) approach or humeral shaft fracture at the Holstein-Lewis level (distal third spiral fracture), which nerve is most classically at risk?",
        "options": {
            "A": "Axillary nerve",
            "B": "Musculocutaneous nerve",
            "C": "Radial nerve",
            "D": "Ulnar nerve",
        },
        "correct_option": "C",
        "explanation": "The Holstein-Lewis fracture is a spiral fracture of the distal third of the humeral shaft associated with entrapment/neurapraxia of the radial nerve as it pierces the lateral intermuscular septum.",
        "reference": "Campbell's Operative Orthopaedics",
        "difficulty": DifficultyLevel.MEDIUM,
    },
    # 3. Hand & Wrist
    {
        "slug": "hand-wrist",
        "question_text": "Which vascular pattern explains the high rate of avascular necrosis (AVN) of the proximal pole following a displaced scaphoid waist fracture?",
        "options": {
            "A": "Retrograde blood supply predominantly entering the distal pole via the dorsal carpal branch of the radial artery",
            "B": "Antegrade supply from the ulnar artery entering the proximal pole",
            "C": "Endosteal supply derived solely from the anterior interosseous artery",
            "D": "Dual balanced supply entering equally at proximal and distal poles",
        },
        "correct_option": "A",
        "explanation": "Approximately 70–80% of the scaphoid (including the proximal pole) is supplied in a retrograde fashion by the dorsal carpal branch of the radial artery entering near the dorsal ridge/distal pole.",
        "reference": "Green's Operative Hand Surgery",
        "difficulty": DifficultyLevel.MEDIUM,
    },
    {
        "slug": "hand-wrist",
        "question_text": "Which intrinsic muscle sign indicates ulnar nerve palsy causing compensatory thumb IP joint flexion during key pinch?",
        "options": {
            "A": "Phalen sign",
            "B": "Froment sign",
            "C": "Finkelstein test",
            "D": "Wartenberg sign",
        },
        "correct_option": "B",
        "explanation": "Froment sign tests adductor pollicis (ulnar nerve). With weakness of adductor pollicis, the patient compensates by flexing the thumb IP joint via flexor pollicis longus (anterior interosseous nerve).",
        "reference": "Green's Operative Hand Surgery",
        "difficulty": DifficultyLevel.EASY,
    },
    # 4. Lower Limb – Hip & Pelvis
    {
        "slug": "lower-limb-hip-pelvis",
        "question_text": "What is the primary arterial supply to the weight-bearing dome of the adult femoral head?",
        "options": {
            "A": "Lateral femoral circumflex artery",
            "B": "Medial femoral circumflex artery (MFCA)",
            "C": "Foveal artery (ligamentum teres)",
            "D": "Obturator artery directly",
        },
        "correct_option": "B",
        "explanation": "The deep branch of the medial femoral circumflex artery (MFCA) gives off the lateral epiphyseal (posteror-superior retinacular) vessels, which provide the dominant blood supply to the adult femoral head.",
        "reference": "Gautier et al., JBJS Br — Hip Anatomy",
        "difficulty": DifficultyLevel.EASY,
    },
    {
        "slug": "lower-limb-hip-pelvis",
        "question_text": "A 76-year-old community ambulator sustains a displaced Garden IV femoral neck fracture. Which treatment generally provides the lowest reoperation rate and reliable functional outcome?",
        "options": {
            "A": "Closed reduction and cannulated screws",
            "B": "Dynamic hip screw (DHS) fixation",
            "C": "Hip arthroplasty (hemiarthroplasty or total hip arthroplasty)",
            "D": "Non-operative bed rest and traction",
        },
        "correct_option": "C",
        "explanation": "Displaced femoral neck fractures (Garden III/IV) in elderly patients carry high rates of AVN and nonunion with internal fixation; arthroplasty (THA for active independent community ambulators, hemiarthroplasty for lower-demand patients) lowers reoperation rates.",
        "reference": "AAOS Clinical Practice Guideline — Hip Fractures",
        "difficulty": DifficultyLevel.MEDIUM,
    },
    # 5. Lower Limb – Knee
    {
        "slug": "lower-limb-knee",
        "question_text": "During anterior drawer/Lachman testing, which manoeuvre is the most sensitive clinical test for an acute ACL tear?",
        "options": {
            "A": "Anterior drawer test at 90° flexion",
            "B": "Lachman test at 20–30° flexion",
            "C": "Posterior sag sign",
            "D": "McMurray test",
        },
        "correct_option": "B",
        "explanation": "The Lachman test performed at 20–30° of knee flexion is the most sensitive physical exam test for both acute and chronic ACL tears because the posterior horn of the medial meniscus and hamstrings offer less secondary restraint than at 90°.",
        "reference": "Orthopaedic Examination — Hoppenfeld",
        "difficulty": DifficultyLevel.EASY,
    },
    {
        "slug": "lower-limb-knee",
        "question_text": "A Segond fracture visible on an AP knee radiograph represents an avulsion of the anterolateral tibial plateau and is pathognomonic for injury to which structure?",
        "options": {
            "A": "Posterior cruciate ligament (PCL)",
            "B": "Anterior cruciate ligament (ACL)",
            "C": "Medial collateral ligament (MCL)",
            "D": "Popliteal tendon",
        },
        "correct_option": "B",
        "explanation": "A Segond fracture is a small cortical avulsion of the lateral tibial rim (anterolateral ligament / capsular attachment) that is strongly associated with an ACL tear (> 75–90% of cases).",
        "reference": "Miller's Review — Sports Medicine & Knee",
        "difficulty": DifficultyLevel.MEDIUM,
    },
    # 6. Foot & Ankle
    {
        "slug": "foot-ankle",
        "question_text": "Which structure is evaluated on an AP foot radiograph to detect a subtle Lisfranc injury by verifying alignment along the medial border of the second metatarsal?",
        "options": {
            "A": "Medial border of the medial cuneiform",
            "B": "Medial border of the middle (second) cuneiform",
            "C": "Lateral border of the cuboid",
            "D": "Anterior process of the calcaneus",
        },
        "correct_option": "B",
        "explanation": "On a weight-bearing AP foot radiograph, the medial border of the 2nd metatarsal must align with the medial border of the middle (2nd) cuneiform. On an oblique view, the medial border of the 4th metatarsal aligns with the medial border of the cuboid.",
        "reference": "Coughlin & Mann's Surgery of the Foot and Ankle",
        "difficulty": DifficultyLevel.MEDIUM,
    },
    {
        "slug": "foot-ankle",
        "question_text": "In the Lauge-Hansen classification of ankle fractures, a Weber C fibular fracture above the syndesmosis combined with a medial malleolus fracture most typically results from which mechanism?",
        "options": {
            "A": "Supination-Adduction (SA)",
            "B": "Supination-External Rotation (SER)",
            "C": "Pronation-External Rotation (PER)",
            "D": "Plantarflexion-Inversion",
        },
        "correct_option": "C",
        "explanation": "Pronation-External Rotation (PER) begins medially (deltoid tear/medial malleolus), ruptures the AITFL, produces a high spiral fibular fracture above the syndesmosis (Weber C), and finally injures the PITFL/posterior malleolus.",
        "reference": "Rockwood & Green's Fractures in Adults",
        "difficulty": DifficultyLevel.HARD,
    },
    # 7. Spine & Spinal Disorders
    {
        "slug": "spine-spinal-disorders",
        "question_text": "A posterolateral (paracentral) disc herniation at the L4–L5 level most commonly compresses which exiting/traversing nerve root?",
        "options": {
            "A": "L4 nerve root",
            "B": "L5 nerve root",
            "C": "S1 nerve root",
            "D": "L3 nerve root",
        },
        "correct_option": "B",
        "explanation": "In the lumbar spine, a standard posterolateral disc herniation compresses the traversing nerve root (L5 at L4–L5). A far-lateral (foraminal) herniation at L4–L5 compresses the exiting L4 root.",
        "reference": "Rothman-Simeone The Spine",
        "difficulty": DifficultyLevel.EASY,
    },
    {
        "slug": "spine-spinal-disorders",
        "question_text": "Which clinical triad or red flag presentation demands urgent surgical decompression within 24–48 hours in lumbar disc herniation?",
        "options": {
            "A": "Isolated mechanical back pain improved by sitting",
            "B": "Cauda equina syndrome (saddle anesthesia, urinary retention/overflow incontinence, bilateral sciatica)",
            "C": "Positive Kemp test with unilateral calf cramp",
            "D": "Morning stiffness lasting less than 15 minutes",
        },
        "correct_option": "B",
        "explanation": "Cauda equina syndrome is a true orthopaedic surgical emergency characterized by urinary retention/incontinence, saddle (perineal) anesthesia, reduced rectal tone, and progressive bilateral lower extremity motor/sensory deficits.",
        "reference": "NICE / BOA Standards for Cauda Equina Syndrome",
        "difficulty": DifficultyLevel.EASY,
    },
    # 8. Paediatric Orthopaedics
    {
        "slug": "paediatric-orthopaedics",
        "question_text": "A 6-year-old boy falls onto an outstretched hand and presents with a Gartland type III extension supracondylar humerus fracture with an absent radial pulse and a pink, warm, well-perfused hand. What is the immediate next step?",
        "options": {
            "A": "Immediate CT angiography before any fracture reduction",
            "B": "Emergent closed reduction and percutaneous K-wire pinning, then reassess perfusion",
            "C": "Long-arm cast in 120° of flexion and discharge home",
            "D": "Primary open vascular bypass before bone stabilization",
        },
        "correct_option": "B",
        "explanation": "For a pink, pulseless supracondylar humerus fracture, urgent closed reduction and percutaneous pinning should be performed first; reduction frequently restores the pulse by relieving brachial artery kinking. Vascular exploration is reserved for a cold, white (dysvascular) hand that remains ischemic after reduction.",
        "reference": "Tachdjian's Pediatric Orthopaedics",
        "difficulty": DifficultyLevel.MEDIUM,
    },
    {
        "slug": "paediatric-orthopaedics",
        "question_text": "In Salter-Harris physeal fracture classification, which type carries the highest risk of physeal growth arrest due to crush injury to the germinal (reserve) zone?",
        "options": {
            "A": "Type I",
            "B": "Type II",
            "C": "Type III",
            "D": "Type V",
        },
        "correct_option": "D",
        "explanation": "Salter-Harris Type V fractures involve axial compression/crush of the physis (germinal/reserve zone), frequently missed on initial radiographs and carrying the highest risk of premature physeal arrest and angular deformity.",
        "reference": "Lovell & Winter's Pediatric Orthopaedics",
        "difficulty": DifficultyLevel.EASY,
    },
    # 9. Orthopaedic Trauma & Fractures
    {
        "slug": "orthopaedic-trauma-fractures",
        "question_text": "According to the Gustilo-Anderson classification, an open tibial shaft fracture with a 6 cm laceration, extensive periosteal stripping, and a major arterial injury requiring vascular repair is classified as:",
        "options": {
            "A": "Grade II",
            "B": "Grade IIIA",
            "C": "Grade IIIB",
            "D": "Grade IIIC",
        },
        "correct_option": "D",
        "explanation": "Any open fracture with an associated arterial injury requiring surgical repair to preserve limb viability is classified as Gustilo-Anderson Grade IIIC regardless of wound size.",
        "reference": "Gustilo & Anderson, JBJS",
        "difficulty": DifficultyLevel.EASY,
    },
    {
        "slug": "orthopaedic-trauma-fractures",
        "question_text": "Which clinical finding is the earliest and most reliable symptom of acute compartment syndrome in a conscious patient?",
        "options": {
            "A": "Loss of distal pulses",
            "B": "Pain out of proportion to the injury and severe pain with passive stretch of the compartment",
            "C": "Pallor and coolness of the toes",
            "D": "Complete motor paralysis",
        },
        "correct_option": "B",
        "explanation": "Pain out of proportion to the injury and exacerbated by passive stretching of the involved muscles is the earliest reliable sign. Pulselessness and paralysis are late signs indicating established ischemic injury.",
        "reference": "AO Principles of Fracture Management",
        "difficulty": DifficultyLevel.EASY,
    },
    # 10. Orthopaedic Oncology & Tumors
    {
        "slug": "orthopaedic-oncology-tumors",
        "question_text": "A 17-year-old presents with progressive knee pain and a metaphyseal lesion of the distal femur showing Codman triangle and a sunburst periosteal reaction on X-ray. What is the most likely diagnosis?",
        "options": {
            "A": "Osteochondroma",
            "B": "Giant cell tumor of bone",
            "C": "Conventional osteosarcoma",
            "D": "Enchondroma",
        },
        "correct_option": "C",
        "explanation": "Osteosarcoma classically presents in adolescents around the knee (distal femur/proximal tibia metaphysis) with aggressive radiographic features including osteoid matrix, Codman triangle, and sunburst periosteal reaction.",
        "reference": "Enneking Musculoskeletal Oncology",
        "difficulty": DifficultyLevel.EASY,
    },
    {
        "slug": "orthopaedic-oncology-tumors",
        "question_text": "Which chromosomal translocation is characteristically associated with Ewing sarcoma?",
        "options": {
            "A": "t(9;22) BCR-ABL",
            "B": "t(11;22)(q24;q12) EWS-FLI1",
            "C": "t(X;18) SS18-SSX",
            "D": "t(12;16) FUS-DDIT3",
        },
        "correct_option": "B",
        "explanation": "Ewing sarcoma is driven by the t(11;22)(q24;q12) translocation creating the EWSR1-FLI1 fusion gene in ~85% of cases. (t(X;18) is synovial sarcoma; t(12;16) is myxoid liposarcoma.)",
        "reference": "Miller's Review — Orthopaedic Oncology",
        "difficulty": DifficultyLevel.HARD,
    },
    # 11. Sports Medicine & Arthroscopy
    {
        "slug": "sports-medicine-arthroscopy",
        "question_text": "When placing a standard posterior portal for shoulder arthroscopy, which anatomical landmark ('soft spot') minimizes risk to the axillary and suprascapular nerves?",
        "options": {
            "A": "Directly beneath the coracoid tip",
            "B": "2 cm inferior and 1 cm medial to the posterolateral corner of the acromion",
            "C": "2 cm superior to the lateral clavicle",
            "D": "At the midpoint of the deltoid tuberosity",
        },
        "correct_option": "B",
        "explanation": "The standard posterior viewing portal is typically placed ~2 cm inferior and 1–2 cm medial to the posterolateral acromial angle in the interval between infraspinatus and teres minor.",
        "reference": "DeLee & Drez's Orthopaedic Sports Medicine",
        "difficulty": DifficultyLevel.MEDIUM,
    },
    {
        "slug": "sports-medicine-arthroscopy",
        "question_text": "Which zone of the meniscus has the richest vascular supply and the highest healing potential after arthroscopic repair?",
        "options": {
            "A": "White-white (inner avascular) zone",
            "B": "Red-red (peripheral vascular) zone",
            "C": "Free inner rim exclusively",
            "D": "All meniscal zones are completely avascular in adults",
        },
        "correct_option": "B",
        "explanation": "The peripheral 10–30% (red-red zone) receives blood supply from the perimeniscal capillary plexus arising from the geniculate arteries, giving longitudinal tears in this zone the best prognosis for healing after repair.",
        "reference": "Miller's Review — Sports Medicine",
        "difficulty": DifficultyLevel.EASY,
    },
    # 12. Arthroplasty & Joint Reconstruction
    {
        "slug": "arthroplasty-joint-reconstruction",
        "question_text": "What is the Lewinnek 'safe zone' for acetabular cup orientation in total hip arthroplasty to help reduce dislocation risk?",
        "options": {
            "A": "Inclination 15° ± 5°, anteversion 5° ± 5°",
            "B": "Inclination 40° ± 10°, anteversion 15° ± 10°",
            "C": "Inclination 60° ± 10°, anteversion 35° ± 10°",
            "D": "Inclination 45° ± 5°, retroversion 10° ± 5°",
        },
        "correct_option": "B",
        "explanation": "Lewinnek classically defined the safe zone as 40° ± 10° of inclination (abduction) and 15° ± 10° of anteversion, although modern practice also accounts for individual spinopelvic mobility.",
        "reference": "Lewinnek et al., JBJS 1978",
        "difficulty": DifficultyLevel.EASY,
    },
    {
        "slug": "arthroplasty-joint-reconstruction",
        "question_text": "During total knee arthroplasty (TKA), excessive internal rotation of the femoral component primarily causes which postoperative complication?",
        "options": {
            "A": "Medial patellar dislocation",
            "B": "Lateral patellar maltracking/subluxation and asymmetric flexion gap tightness medially",
            "C": "Isolated posterior knee hyperextension",
            "D": "Anterior tibial slope collapse",
        },
        "correct_option": "B",
        "explanation": "Internal rotation of the femoral component lateralizes the relative trochlear groove angle, increasing Q-angle forces and causing lateral patellar maltracking, subluxation, or pain, alongside a trapezoidal flexion gap.",
        "reference": "Insall & Scott Surgery of the Knee",
        "difficulty": DifficultyLevel.HARD,
    },
    # 13. Infections, Bone & Joint Sepsis
    {
        "slug": "infections-bone-joint-sepsis",
        "question_text": "Which four parameters comprise the Kocher criteria used to differentiate pediatric septic arthritis of the hip from transient synovitis?",
        "options": {
            "A": "Age > 10, CRP > 5, swelling, positive blood culture",
            "B": "Fever > 38.5°C, non-weight bearing, ESR > 40 mm/hr, WBC > 12,000 cells/mm³",
            "C": "Rash, joint erythema, uric acid > 7, ANA positive",
            "D": "Night pain, weight loss, ALP > 300, lytic lesion",
        },
        "correct_option": "B",
        "explanation": "Kocher criteria consist of: (1) non-weight bearing, (2) fever > 38.5°C, (3) ESR > 40 mm/hr, and (4) serum WBC > 12,000/mm³. Presence of all 4 predicts ~99% probability of septic arthritis.",
        "reference": "Kocher et al., JBJS 1999",
        "difficulty": DifficultyLevel.MEDIUM,
    },
    {
        "slug": "infections-bone-joint-sepsis",
        "question_text": "What is the most common causative organism of acute prosthetic joint infection (PJI) and acute hematogenous osteomyelitis overall?",
        "options": {
            "A": "Pseudomonas aeruginosa",
            "B": "Staphylococcus aureus",
            "C": "Salmonella enterica",
            "D": "Borrelia burgdorferi",
        },
        "correct_option": "B",
        "explanation": "Staphylococcus aureus is the most common overall pathogen in acute hematogenous osteomyelitis and acute PJI (followed closely by coagulase-negative staphylococci such as S. epidermidis in chronic/biofilm-associated PJI).",
        "reference": "MSIS / ICM Criteria for PJI",
        "difficulty": DifficultyLevel.EASY,
    },
    # 14. Metabolic Bone Disease & Rheumatology
    {
        "slug": "metabolic-bone-disease-rheumatology",
        "question_text": "According to the World Health Organization (WHO), osteoporosis on a DEXA scan is defined by a T-score of:",
        "options": {
            "A": "Between -1.0 and -2.5",
            "B": "Less than or equal to -2.5",
            "C": "Greater than -1.0",
            "D": "Z-score less than -1.0 only",
        },
        "correct_option": "B",
        "explanation": "WHO defines normal bone density as T-score ≥ -1.0, osteopenia as -1.0 to -2.5, and osteoporosis as T-score ≤ -2.5 (or ≤ -2.5 with fragility fracture = severe osteoporosis).",
        "reference": "WHO Osteoporosis Diagnostic Criteria",
        "difficulty": DifficultyLevel.EASY,
    },
    {
        "slug": "metabolic-bone-disease-rheumatology",
        "question_text": "Synovial fluid microscopy demonstrating needle-shaped, negatively birefringent intracellular crystals under polarized light confirms which diagnosis?",
        "options": {
            "A": "Calcium pyrophosphate deposition (CPPD / pseudogout)",
            "B": "Gout (monosodium urate)",
            "C": "Rheumatoid arthritis",
            "D": "Septic arthritis",
        },
        "correct_option": "B",
        "explanation": "Monosodium urate (gout) crystals are needle-shaped and negatively birefringent (yellow when parallel to the compensator axis). CPPD crystals are rhomboid-shaped and weakly positively birefringent.",
        "reference": "Miller's Review — Metabolic & Inflammatory Disease",
        "difficulty": DifficultyLevel.EASY,
    },
    # 15. Imaging, Physical Exam & Rehab
    {
        "slug": "imaging-physical-exam-rehab",
        "question_text": "On a lateral ankle radiograph, Böhler's angle is measured to evaluate depression of the posterior facet in calcaneal fractures. What is the normal range of Böhler's angle?",
        "options": {
            "A": "5° to 15°",
            "B": "20° to 40°",
            "C": "50° to 70°",
            "D": "90° to 110°",
        },
        "correct_option": "B",
        "explanation": "Normal Böhler's angle lies between 20° and 40°. Flattening below 20° (or negative angle) indicates significant loss of calcaneal height and collapse of the posterior articular facet.",
        "reference": "Greenspan's Orthopedic Imaging",
        "difficulty": DifficultyLevel.MEDIUM,
    },
    {
        "slug": "imaging-physical-exam-rehab",
        "question_text": "A positive Trendelenburg sign (contralateral pelvis drops during single-leg stance) indicates weakness of which muscle group on the stance side?",
        "options": {
            "A": "Hip adductors (obturator nerve)",
            "B": "Hip abductors — gluteus medius and minimus (superior gluteal nerve)",
            "C": "Hip flexors — iliopsoas (femoral nerve)",
            "D": "Knee extensors — quadriceps femoris (femoral nerve)",
        },
        "correct_option": "B",
        "explanation": "During single-leg stance, the stance-side hip abductors (gluteus medius and minimus, innervated by the superior gluteal nerve) stabilize the pelvis. Weakness causes the opposite hemipelvis to sag downward.",
        "reference": "Hoppenfeld — Physical Examination of the Spine & Extremities",
        "difficulty": DifficultyLevel.EASY,
    },
]


def seed_database(db: Session, seed_mcqs: bool = True) -> dict:
    """Idempotently seed categories, optional starter MCQs, and optional env Super Admin."""
    settings = get_settings()
    summary = {"categories_added": 0, "mcqs_added": 0, "super_admin_created": False}

    existing_cats = {c.slug: c for c in db.scalars(select(Category)).all()}
    for idx, cat_data in enumerate(ORTHO_CATEGORIES, start=1):
        if cat_data["slug"] not in existing_cats:
            cat = Category(
                name=cat_data["name"],
                slug=cat_data["slug"],
                short_code=cat_data["short_code"],
                description=cat_data["description"],
                display_order=idx,
            )
            db.add(cat)
            db.flush()
            existing_cats[cat.slug] = cat
            summary["categories_added"] += 1

    existing_names = {
        category.name.casefold(): category
        for category in db.scalars(select(Category)).all()
    }
    next_order = (db.scalar(select(func.max(Category.display_order))) or 0) + 1
    for name, slug, short_code, description in CORE_SPECIALTIES:
        equivalent_slug = {
            "Trauma": "orthopaedic-trauma-fractures",
            "Paediatric Orthopaedics": "paediatric-orthopaedics",
            "Spine": "spine-spinal-disorders",
            "Arthroplasty": "arthroplasty-joint-reconstruction",
            "Sports Medicine": "sports-medicine-arthroscopy",
            "Musculoskeletal Oncology": "orthopaedic-oncology-tumors",
            "Hand Surgery": "hand-wrist",
            "Foot and Ankle": "foot-ankle",
            "Basic Sciences": "basic-science-biomechanics",
            "General Orthopaedics": "general-orthopaedics",
        }[name]
        if slug in existing_cats or name.casefold() in existing_names:
            continue
        category = db.scalar(
            select(Category).where(
                (Category.slug == equivalent_slug)
                | Category.name.ilike(name)
                | (Category.short_code == short_code)
            )
        )
        if category:
            continue
        category = Category(
            name=name,
            slug=slug,
            short_code=short_code,
            description=description,
            display_order=next_order,
        )
        next_order += 1
        db.add(category)
        db.flush()
        existing_cats[slug] = category
        summary["categories_added"] += 1

    # Only seed starter MCQs when the bank is completely empty so user deletions stick
    if seed_mcqs:
        mcq_count = db.scalar(select(func.count(MCQ.id))) or 0
        if mcq_count == 0:
            for item in STARTER_MCQS:
                cat = existing_cats.get(item["slug"])
                if not cat:
                    continue
                db.add(
                    MCQ(
                        category_id=cat.id,
                        question_text=item["question_text"],
                        options=item["options"],
                        correct_option=item["correct_option"],
                        explanation=item["explanation"],
                        reference=item.get("reference"),
                        difficulty=item["difficulty"],
                        status=McqStatus.PUBLISHED,
                        tags=["high-yield", cat.short_code.lower()],
                    )
                )
                summary["mcqs_added"] += 1

    # Optional Super Admin creation solely from environment variables (never hardcoded passwords)
    admin_email = (settings.super_admin_email or "").strip().lower()
    admin_password = (settings.super_admin_password or "").strip()
    if admin_email and admin_password:
        existing_admin = db.scalar(select(User).where(User.email == admin_email))
        if not existing_admin:
            db.add(
                User(
                    full_name=settings.super_admin_name.strip() or "Super Admin",
                    email=admin_email,
                    password_hash=hash_password(admin_password),
                    role=UserRole.SUPER_ADMIN,
                    is_active=True,
                    institution="ROM – RANA'S Ortho MCQs",
                )
            )
            summary["super_admin_created"] = True

    db.commit()
    logger.info("Seed completed: %s", summary)
    return summary


if __name__ == "__main__":
    from app.database import Base, get_engine, get_session_factory

    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    session_factory = get_session_factory()
    with session_factory() as session:
        result = seed_database(session, seed_mcqs=True)
        print("Database seeded:", result)
