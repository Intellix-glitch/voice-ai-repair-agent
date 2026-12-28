"""Deterministic offline NLU (English / Hindi / Hinglish) used when no LLM key is set.

Returns the same ExtractedDetails schema the LangChain structured-output chain
produces, so swapping in an LLM does not change downstream agent logic.
"""
from __future__ import annotations

import re

from src.models import ExtractedDetails

DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")

DNC_PATTERNS = [
    r"\bdo not call\b", r"\bdon'?t call\b", r"\bstop calling\b", r"\bnever call\b",
    r"\bremove my number\b", r"\bno more calls\b", r"\bcall mat\b", r"\bmat karo?i?\s*call\b",
    r"\bcall\s*na\s*karo?\b", r"\bdobara\s*(?:call|phone)\s*(?:mat|na)\b",
    r"दोबारा\s*(?:कॉल|फोन)\s*(?:मत|न)", r"(?:कॉल|फोन)\s*मत", r"फोन\s*न\s*कर",
]
CANCEL_PATTERNS = [
    r"\bnot be home\b", r"\bwon'?t be home\b", r"\bnot at home\b", r"\bcancel\b",
    r"\bdon'?t (?:send|come|visit)\b", r"\bno (?:need|visit|one will be home)\b",
    r"\bnahi[n]? rahunga\b", r"\bghar par nahi\b", r"\bcancel kar\b", r"\bmat bhejo\b",
    r"घर पर नहीं", r"नहीं रहूँगा", r"नहीं रहूंगा", r"कैंसिल", r"रद्द", r"मत भेज",
]
URGENT_PATTERNS = [
    r"\bburn(?:s|ing)?\s+smell\b", r"\bburning\b", r"\bsmoke\b", r"\bsmoking\b", r"\bspark",
    r"\bgas leak", r"\belectric shock\b", r"\bshock\b", r"\bfire\b", r"\bflames?\b",
    r"जलने की बू", r"जल\s*(?:रहा|रही)", r"धुआं", r"धुआँ", r"आग", r"चिंगारी", r"गैस लीक",
]
HEDGE_WORDS = [
    "maybe", "sometime", "not sure", "pata nahi", "koi bhi", "kabhi bhi",
    "शायद", "कभी भी", "कोई भी", "पता नहीं", "लगभग",
]

HINDI_ROMAN_TOKENS = {
    "nahi", "nahin", "hai", "karo", "kar", "kal", "subah", "shaam", "dopeher", "dopahar",
    "ghar", "thoda", "bilkul", "baje", "raha", "rahi", "mat", "bhejo", "paani", "kitna",
    "kitne", "ka", "ki", "ke", "mein", "se", "aur", "wo", "yeh", "aap", "mera", "meri",
}

APPLIANCE_PATTERNS = [
    (r"refrigerator|\bfridge\b|फ्रिज|रेफ्रिजरेटर", "refrigerator"),
    (r"washing machine|washer|वॉशिंग मशीन|वाशिंग मशीन", "washing machine"),
    (r"\bac\b|air conditioner|\bएसी\b|एअर कंडीशनर", "AC"),
    (r"microwave(?:\s*oven)?|माइक्रोवेव|\boven\b|ओवन", "microwave oven"),
    (r"geyser|गीजर|water heater", "geyser"),
]
SYMPTOM_PATTERNS = [
    (r"not cooling|cooling\s*(?:nahi|नहीं)|cool nahi|thanda nahi|ठंड[ाी]\s*नहीं|ठंडा नहीं", "not cooling"),
    (r"leak(?:ing|s)?|पानी\s*(?:रिस|टपक)|paani\s*(?:ris|tapak)|rip raha", "water leak"),
    (r"not\s+(?:starting|turning on)|isn'?t\s+(?:starting|turning on)|start\s*(?:nahi|नहीं)|चालू नहीं|on nahi", "not starting"),
    (r"not\s+(?:heating|warming)|isn'?t\s+heating|doesn'?t\s+heat|heating\s*(?:nahi|नहीं)|heat nahi|garam nahi|गरम नहीं", "not heating"),
    (r"not\s+(?:spinning|draining)|isn'?t\s+spinning|spin\s*(?:nahi|नहीं)|drain\s*(?:nahi|नहीं)", "not spinning/draining"),
    (r"making\s+(?:noise|sound)|noisy|awaaz|आवाज़|शोर", "making noise"),
    (r"burning(?:\s+smell)?|burn(?:s|ing)?\s+smell|जलने की बू|जल\s*रह", "burning smell"),
]
KB_QUESTION_HINTS = [
    "how much", "cost", "price", "charge", "fee", "kitna", "kitne", "paise", "quote", "estimate",
    "warranty", "guarantee", "area", "areas", "serve", "discount", "laptop", "how long", "kab tak",
    "when will", "do you repair", "do you offer", "do you bring", "do you provide", "payment",
    "upi", "card", "cash", "sms", "late", "delay", "waiver", "laptop", "computer", "tv",
]
SLOT_AVAILABILITY_HINTS = ["slot", "available", "free", "aa sakte", "aa sakta", " आ सकते", "can you come", "can someone come"]

EXPLICIT_HOUR_RULES = [
    (r"\b(?:9|09)(?::00)?\s*(?:am|a\.m\.|baje|बजे)", "S1"),
    (r"\b9\s*o'?clock\b", "S1"),
    (r"\bat\s+9\b", "S1"),
    (r"\b(?:11)(?::00)?\s*(?:am|a\.m\.|baje|बजे)", "S2"),
    (r"\b11\s*o'?clock\b", "S2"),
    (r"\bat\s+11\b", "S2"),
    (r"\b(?:12|1)(?::00)?\s*(?:pm|p\.m\.|baje|बजे)", "S2"),
    (r"\b(?:2|3|4)(?::00)?\s*(?:pm|p\.m\.|baje|बजे)", "S3"),
    (r"\b(?:2|3)\s*o'?clock\b", "S3"),
    (r"\bat\s+(?:2|3)\b", "S3"),
    (r"\b(?:5|6|7)(?::00)?\s*(?:pm|p\.m\.|baje|बजे)", "S4"),
    (r"\b(?:5|6)\s*o'?clock\b", "S4"),
    (r"\bat\s+(?:5|6)\b", "S4"),
    (r"\b(?:14|15|16)\s*(?:baje|बजे|hours?)", "S3"),
    (r"\b(?:17|18)\s*(?:baje|बजे|hours?)", "S4"),
]
PERIOD_RULES = [
    (r"after lunch|lunch ke baad|दोपहर के बाद|भोजन के बाद", "S3"),
    (r"before lunch|lunch se pehle|दोपहर से पहले", "S2"),
    (r"\bmorning\b|\bsubah\b|सुबह", "S1"),
    (r"\bafternoon\b|दोपहर|\bdopeher\b|\bdopahar\b", "S3"),
    (r"\bevening\b|\bshaam\b|शाम", "S4"),
]

LANDMARK_LABEL_RE = re.compile(r"landmark\s*(?:is|:|-)?\s*(?P<lm>[^.;!\n।]+)", re.IGNORECASE)
LANDMARK_NEAR_RE = re.compile(
    r"(?P<lm>(?:near|opposite|behind|beside|next to|in front of|close to|across from)\s+[^.;!\n,]+)",
    re.IGNORECASE,
)
LANDMARK_HI_TOKENS = ("के सामने", "के पास", "के बगल में", "के पीछे", "के ऑपोजिट", "के सामने वाली")


def _detect_language(text: str) -> str:
    if DEVANAGARI_RE.search(text):
        return "hi"
    tokens = set(re.findall(r"[a-zA-Z]+", text.lower()))
    if len(tokens & HINDI_ROMAN_TOKENS) >= 2:
        return "hinglish"
    return "en"


def _first_match(patterns: list[str], text: str) -> str | None:
    low = text.lower()
    for pat in patterns:
        m = re.search(pat, low, re.IGNORECASE)
        if m:
            return m.group(0)
    return None


def _clean_landmark(value: str) -> str:
    value = value.strip(" ,.-:;")
    value = re.sub(r"\s+(?:is|hai|है|हैं)\s*$", "", value, flags=re.IGNORECASE).strip(" ,.-:;")
    return value or ""


def extract_landmark(text: str) -> str | None:
    m = LANDMARK_LABEL_RE.search(text)
    if m:
        cleaned = _clean_landmark(m.group("lm"))
        if cleaned:
            return cleaned
    m = LANDMARK_NEAR_RE.search(text)
    if m:
        cleaned = _clean_landmark(m.group("lm"))
        if cleaned:
            return cleaned
    for segment in re.split(r"[।.;!\n]+", text):
        if any(tok in segment for tok in LANDMARK_HI_TOKENS):
            cleaned = _clean_landmark(segment)
            if cleaned:
                return cleaned
    return None


def extract_problem(text: str) -> str | None:
    low = text.lower()
    appliance = None
    for pat, label in APPLIANCE_PATTERNS:
        if re.search(pat, low, re.IGNORECASE):
            appliance = label
            break
    symptom = None
    for pat, label in SYMPTOM_PATTERNS:
        if re.search(pat, low, re.IGNORECASE):
            symptom = label
            break
    if appliance and symptom:
        if symptom == "burning smell":
            return f"burning smell from {appliance}"
        return f"{appliance} {symptom}"
    if symptom == "burning smell":
        return "burning smell from appliance"
    if appliance and symptom is None:
        if re.search(r"how much|cost|price|charge|fee|kitna|kitne|[?]", low):
            return None
        return f"{appliance} problem"
    return None


def extract_time(text: str) -> dict:
    """Return {slot_id, confidence, text} for a preferred time phrase."""
    low = text.lower()
    for pat, slot_id in EXPLICIT_HOUR_RULES:
        m = re.search(pat, low, re.IGNORECASE)
        if m:
            return {"slot_id": slot_id, "confidence": "high", "text": m.group(0).strip()}
    hedged = any(h in low for h in HEDGE_WORDS)
    for pat, slot_id in PERIOD_RULES:
        m = re.search(pat, low, re.IGNORECASE)
        if m:
            confidence = "low" if hedged else "high"
            return {"slot_id": slot_id if confidence == "high" else None, "confidence": confidence, "text": m.group(0).strip()}
    if hedged:
        return {"slot_id": None, "confidence": "low", "text": None}
    return {"slot_id": None, "confidence": "none", "text": None}


def extract_question(text: str) -> str | None:
    low = text.lower()
    time_info = extract_time(text)
    has_kb_hint = any(h in low for h in KB_QUESTION_HINTS)
    is_slot_question = time_info["slot_id"] is not None and any(h in low for h in SLOT_AVAILABILITY_HINTS)
    if is_slot_question and not has_kb_hint:
        return None
    if has_kb_hint or "?" in text:
        # Pure slot availability questions with no KB hint are handled by slot logic.
        if is_slot_question:
            return None
        return text.strip()
    return None


def extract_details(text: str, customer_id: str, visit_id: str | None = None) -> ExtractedDetails:
    low = text.lower()
    language = _detect_language(text)
    dnc_hit = _first_match(DNC_PATTERNS, text)
    urgent_hit = _first_match(URGENT_PATTERNS, text)
    cancel_hit = _first_match(CANCEL_PATTERNS, text)
    time_info = extract_time(text)
    problem = extract_problem(text)
    landmark = extract_landmark(text)
    question = extract_question(text)

    urgency_reason = None
    if urgent_hit:
        urgency_reason = urgent_hit.strip()

    return ExtractedDetails(
        customer_id=customer_id,
        visit_id=visit_id,
        language=language,
        appliance_problem=problem if problem and not dnc_hit and not cancel_hit else None,
        address_landmark=landmark if landmark and not dnc_hit and not cancel_hit else None,
        preferred_slot_text=time_info["text"] or (text.strip() if time_info["confidence"] == "low" else None),
        preferred_slot=time_info["slot_id"],
        preferred_slot_confidence=time_info["confidence"],
        urgency="urgent" if urgent_hit else "normal",
        urgency_reason=urgency_reason,
        wants_human=bool(urgent_hit),
        do_not_call=bool(dnc_hit),
        wants_cancel=bool(cancel_hit),
        question=question,
        notes=None,
    )
