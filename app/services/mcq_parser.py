"""Intelligent parser extracting structured MCQs from raw PDF / OCR text."""

from __future__ import annotations

import re
from typing import Dict, List, Optional

# Keyword dictionary mapping extracted question stems to the 15 orthopaedic category slugs
CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "basic-science-biomechanics": [
        "collagen", "osteoblast", "osteoclast", "wolff", "perren", "strain", "biomechanic",
        "stress-strain", "young's modulus", "callus", "haversian", "proteoglycan", "chondrocyte",
        "titanium", "uhmwpe", "bmp", "bone healing", "physeal biology", "alloy",
    ],
    "upper-limb-shoulder": [
        "shoulder", "rotator cuff", "supraspinatus", "glenohumeral", "bankart", "hill-sachs",
        "slap", "acromioclavicular", "clavicle", "scapula", "humerus", "holstein-lewis",
        "elbow", "olecranon", "radial head", "terrible triad", "biceps", "frozen shoulder",
    ],
    "hand-wrist": [
        "hand", "wrist", "scaphoid", "distal radius", "colles", "smith", "carpal tunnel",
        "median nerve", "ulnar nerve", "froment", "phalen", "tinel", "dupuytren", "trigger finger",
        "de quervain", "flexor tendon", "extensor", "lunate", "kienbock", "bennett", "rolando", "tfcc",
    ],
    "lower-limb-hip-pelvis": [
        "hip", "pelvis", "pelvic", "acetabulum", "acetabular", "femoral neck", "intertrochanteric",
        "subtrochanteric", "garden", "pauwels", "mfca", "avn", "avascular necrosis", "femoral head",
        "labrum", "fai", "cam", "pincer", "piriformis", "sciatic", "tile", "young-burgess",
    ],
    "lower-limb-knee": [
        "knee", "meniscus", "meniscal", "patella", "patellar", "patellofemoral", "lachman",
        "segond", "mcl", "lcl", "posterolateral corner", "tibial plateau", "schatzker", "mcmurray",
        "osteochondritis", "popliteal", "quadriceps", "high tibial osteotomy",
    ],
    "foot-ankle": [
        "foot", "ankle", "malleolus", "weber", "lauge-hansen", "syndesmosis", "lisfranc",
        "talus", "hawkins", "calcaneus", "bohler", "gissane", "achilles", "thompson",
        "hallux valgus", "charcot", "plantar fasciitis", "pes planus", "jones fracture", "tarsal",
    ],
    "spine-spinal-disorders": [
        "spine", "spinal", "cervical", "thoracic", "lumbar", "sacral", "disc herniation",
        "cauda equina", "stenosis", "spondylolisthesis", "spondylolysis", "scoliosis", "kyphosis",
        "myelopathy", "radiculopathy", "atlas", "axis", "odontoid", "hangman", "jefferson", "chance",
    ],
    "paediatric-orthopaedics": [
        "child", "pediatric", "paediatric", "year-old boy", "year-old girl", "infant", "salter-harris",
        "physis", "physeal", "ddh", "hip dysplasia", "ortolani", "barlow", "perthes", "scfe",
        "slipped capital", "clubfoot", "ctev", "ponseti", "supracondylar", "gartland", "greenstick",
        "torus", "toddler", "osgood",
    ],
    "orthopaedic-trauma-fractures": [
        "open fracture", "gustilo", "compartment syndrome", "fasciotomy", "polytrauma",
        "damage control", "fat embolism", "nonunion", "malunion", "external fixator",
        "intramedullary nail", "atls", "hemorrhage", "massive transfusion", "mang", "amputation",
        "tibial shaft", "femoral shaft", "shock",
    ],
    "orthopaedic-oncology-tumors": [
        "tumor", "tumour", "sarcoma", "osteosarcoma", "ewing", "chondrosarcoma", "giant cell",
        "osteoid osteoma", "osteochondroma", "enchondroma", "aneurysmal bone cyst", "unicameral",
        "codman", "sunburst", "onion skin", "biopsy", "enneking", "metastatic", "mirels", "myeloma",
    ],
    "sports-medicine-arthroscopy": [
        "arthroscopy", "arthroscopic", "acl", "pcl", "portal", "hamstring graft", "btb",
        "athlete", "return to play", "stress fracture", "runner", "rugby", "football",
        "red-red zone", "white-white", "bankart repair", "microfracture", "oats", "maci",
    ],
    "arthroplasty-joint-reconstruction": [
        "arthroplasty", "tha", "tka", "total hip", "total knee", "hemiarthroplasty", "lewinnek",
        "acetabular cup", "femoral stem", "cement", "pmma", "bearing", "polyethylene", "ceramic",
        "loosening", "osteolysis", "periprosthetic", "vancouver", "spacer", "revision", "alignment",
    ],
    "infections-bone-joint-sepsis": [
        "septic", "infection", "osteomyelitis", "kocher", "staphylococcus", "mrsa", "pseudomonas",
        "salmonella", "pji", "msis", "biofilm", "necrotizing fasciitis", "lrinec", "brodie",
        "sequestrum", "involucrum", "ciprofloxacin", "vancomycin", "tuberculosis", "pott", "crp", "esr",
    ],
    "metabolic-bone-disease-rheumatology": [
        "osteoporosis", "osteopenia", "dexa", "t-score", "osteomalacia", "rickets", "paget",
        "hyperparathyroid", "brown tumor", "gout", "urate", "cppd", "pseudogout", "birefringent",
        "rheumatoid", "ankylosing", "psoriatic", "bisphosphonate", "vitamin d", "calcium", "alp", "pth",
    ],
    "imaging-physical-exam-rehab": [
        "radiograph", "mri", "ct scan", "angle", "trendelenburg", "gait", "emg", "nerve conduction",
        "orthosis", "prosthesis", "brace", "rehabilitation", "physical exam", "special test",
        "sensitiv", "specific", "shenton", "baumann", "hilgenreiner", "perkin", "cobb angle",
    ],
}

# Precompiled regexes for common MCQ formats
_QUESTION_START_RE = re.compile(
    r"(?m)^(?:\s*(?:Q(?:uestion)?\s*\.?\s*)?(\d{1,3})\s*[\.\)\:\-]\s+)(.+)"
)
_OPTION_LINE_RE = re.compile(
    r"(?m)^\s*(?:\(([A-Ea-e])\)|([A-Ea-e])\s*[\.\)\:\-])\s+(.+)$"
)
_ANSWER_RE = re.compile(
    r"(?i)(?:correct\s+answer|correct\s+option|answer|ans|key)\s*[\:\-\=\.]?\s*\(?([A-E])\)?\b"
)
_EXPLANATION_RE = re.compile(
    r"(?is)(?:explanation|rationale|discussion|reason|ref(?:erence)?)\s*[\:\-\.]\s*(.+)$"
)
_ANSWER_KEY_PAIR_RE = re.compile(r"\b(\d{1,3})\s*[\.\)\:\-\s]\s*\(?([A-E])\)?\b")


def guess_category_slug(text: str, default_slug: str = "orthopaedic-trauma-fractures") -> str:
    """Heuristically classify an MCQ into one of the 15 orthopaedic categories."""
    lowered = text.lower()
    best_slug = default_slug
    best_score = 0
    for slug, keywords in CATEGORY_KEYWORDS.items():
        score = sum(1 for kw in keywords if kw in lowered)
        if score > best_score:
            best_score = score
            best_slug = slug
    return best_slug


def _extract_answer_key_map(raw_text: str) -> tuple[str, dict[int, str]]:
    """Detect and strip a trailing 'Answer Key' section if present."""
    match = re.search(r"(?im)^\s*(?:answer\s*key|answers|key)\s*[:\-]?\s*$", raw_text)
    if not match:
        return raw_text, {}

    key_section = raw_text[match.end() :]
    body = raw_text[: match.start()]
    pairs: dict[int, str] = {}
    for num_str, opt in _ANSWER_KEY_PAIR_RE.findall(key_section):
        try:
            pairs[int(num_str)] = opt.upper()
        except ValueError:
            continue
    return body, pairs


def question_numbers_from_text(raw_text: str) -> list[int]:
    """Return numbered question starts, including questions that continue across pages."""
    if not raw_text or not raw_text.strip():
        return []
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    body, _ = _extract_answer_key_map(normalized)
    return [int(match.group(1)) for match in _QUESTION_START_RE.finditer(body)]


def parse_mcqs_from_text(raw_text: str, slug_to_cat_id: dict[str, int]) -> List[dict]:
    """Parse numbered MCQs with A-E options, answers, explanations, and auto-category tagging."""
    if not raw_text or not raw_text.strip():
        return []

    # Normalize line endings & smart quotes/bullets from PDF/OCR
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u2018", "'").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    body, answer_key = _extract_answer_key_map(text)

    matches = list(_QUESTION_START_RE.finditer(body))
    if not matches:
        return []

    default_cat_id = next(iter(slug_to_cat_id.values()), 1)
    parsed: List[dict] = []

    for i, m in enumerate(matches):
        q_num = int(m.group(1))
        block_start = m.start()
        block_end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        block = body[block_start:block_end].strip()

        # Strip leading question number prefix from first line
        block_no_num = re.sub(
            r"^\s*(?:Q(?:uestion)?\s*\.?\s*)?\d{1,3}\s*[\.\)\:\-]\s+", "", block, count=1
        )

        # Find option lines
        opt_matches = list(_OPTION_LINE_RE.finditer(block_no_num))
        if len(opt_matches) < 2:
            continue

        stem = re.sub(r"\s+", " ", block_no_num[: opt_matches[0].start()]).strip()
        if len(stem) < 10:
            continue

        options: Dict[str, str] = {}
        last_opt_end = opt_matches[-1].end()
        for j, om in enumerate(opt_matches):
            letter = (om.group(1) or om.group(2) or "").upper()
            if letter in options:
                # Duplicate option letter likely indicates a new section bleed
                continue
            seg_end = opt_matches[j + 1].start() if j + 1 < len(opt_matches) else len(block_no_num)
            opt_text = block_no_num[om.start(3) : seg_end].strip()

            # For the final option, strip trailing Answer: / Explanation: markers
            if j == len(opt_matches) - 1:
                ans_split = _ANSWER_RE.search(opt_text)
                exp_split = _EXPLANATION_RE.search(opt_text)
                cut_points = [p.start() for p in (ans_split, exp_split) if p]
                if cut_points:
                    opt_text = opt_text[: min(cut_points)].strip()
                    last_opt_end = om.start(3) + min(cut_points)
            options[letter] = re.sub(r"\s+", " ", opt_text).strip(" .;:")

        if len(options) < 2:
            continue

        tail = block_no_num[last_opt_end:].strip()
        correct_opt: Optional[str] = None
        ans_m = _ANSWER_RE.search(tail) or _ANSWER_RE.search(block_no_num)
        if ans_m:
            candidate = ans_m.group(1).upper()
            if candidate in options:
                correct_opt = candidate

        if not correct_opt and q_num in answer_key and answer_key[q_num] in options:
            correct_opt = answer_key[q_num]

        explanation = ""
        exp_m = _EXPLANATION_RE.search(tail)
        if exp_m:
            explanation = re.sub(r"\s+", " ", exp_m.group(1)).strip()

        slug = guess_category_slug(stem + " " + " ".join(options.values()) + " " + explanation)
        suggested_cat_id = slug_to_cat_id.get(slug, default_cat_id)

        parsed.append(
            {
                "question_number": q_num,
                "question_text": stem,
                "options": options,
                "correct_option": correct_opt or next(iter(options.keys())),
                "answer_detected": bool(correct_opt),
                "explanation": explanation,
                "suggested_category_id": suggested_cat_id,
                "suggested_category_slug": slug,
                "difficulty": "medium",
            }
        )

    return parsed
