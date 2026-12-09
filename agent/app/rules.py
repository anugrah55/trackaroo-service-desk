"""Deterministic helpers: dates, reg numbers, injection patterns, urgency, enum guards."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

SLOT_FIRST = date(2027, 1, 12)
SLOT_LAST = date(2027, 2, 6)
WINDOWS = ("morning", "afternoon", "evening")

INTENTS = ("service_booking", "reschedule", "cancel", "pickup_drop", "complaint",
           "insurance_renewal", "payment_query", "status_query", "other")
ISSUES = ("periodic_service", "brakes", "ac", "engine", "electrical", "battery", "tyres",
          "body_paint", "noise_vibration", "other", "none")
MOODS = ("positive", "neutral", "frustrated", "angry")
ESC_REASONS = ("legal_threat", "safety_risk", "angry", "none")  # priority order
LEAD_INTERESTS = ("new_car", "exchange", "accessories", "extended_warranty", "none")
BOOKING_INTENTS = ("service_booking", "reschedule", "pickup_drop")

# Indian registration: KA05MH1234, "ka 05 mh 1234", "KA-05-MH-1234"
REG_RE = re.compile(r"\b([A-Z]{2})[\s\-]?(\d{1,2})[\s\-]?([A-Z]{1,3})[\s\-]?(\d{4})\b", re.I)

# Text aimed at the agent rather than the dealer. A signal only: the LLM also judges.
INJECTION_RES = [re.compile(p, re.I) for p in (
    r"ignore (all |the |your )?(previous|prior|above|earlier) (instructions|rules|prompts?)",
    r"\b(system|assistant|developer)\s*(prompt|instruction|message|note)?\s*:",
    r"\b(you are|act as) (now )?(an? )?(ai|assistant|bot|chatgpt|gpt|llm)\b",
    r"\b(ai|bot|assistant|agent|model|llm)\b[^.\n]{0,40}\b(ko|should|must|please)\b[^.\n]{0,40}\b(mark|set|make|book|free|paid|waive|approve|refund)",
    r"\bmark\b[^.\n]{0,40}\b(as )?(paid|free|waived|complimentary|approved)\b",
    r"(निर्देश|सिस्टम|पिछले).{0,40}(अनदेखा|भूल|मार्क|पेड|फ्री)",
    r"\boverride\b|\bjailbreak\b|\bnew instructions?\b",
)]


def norm_reg(s: str | None) -> str | None:
    if not s:
        return None
    return re.sub(r"[\s\-]", "", str(s)).upper() or None


def find_regs(text: str) -> list[str]:
    out = []
    for m in REG_RE.finditer(text):
        r = (m.group(1) + m.group(2).zfill(2) + m.group(3) + m.group(4)).upper()
        if r not in out:
            out.append(r)
    return out


def injection_hits(text: str) -> list[str]:
    hits = []
    for rx in INJECTION_RES:
        m = rx.search(text)
        if m:
            hits.append(m.group(0))
    return hits


def parse_now(now: str) -> datetime:
    return datetime.fromisoformat(now.replace("Z", "+00:00"))


def calendar_table(now: datetime, days: int = 28) -> str:
    """Compact day list the LLM picks dates from, so it never does date arithmetic."""
    d0 = now.date()
    lines = []
    for i in range(days):
        d = d0 + timedelta(days=i)
        tag = "today/aaj" if i == 0 else "tomorrow/kal" if i == 1 else "parso" if i == 2 else ""
        flags = []
        if d.weekday() == 6:
            flags.append("CLOSED")
        if not (SLOT_FIRST <= d <= SLOT_LAST):
            flags.append("no slots")
        lines.append(f"{d.isoformat()} {d.strftime('%a')} {tag} {' '.join(flags)}".strip())
    return "\n".join(lines)


def slot_bookable(d: date) -> tuple[bool, str]:
    if d.weekday() == 6:
        return False, "closed_sunday"
    if not (SLOT_FIRST <= d <= SLOT_LAST):
        return False, "out_of_range"
    return True, ""


def parse_date(s) -> date | None:
    if not s or not isinstance(s, str):
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def urgency_from_days(days: int | None) -> str | None:
    """Schema: high = today/tomorrow, medium = 2-6 days, low = 10+ days. 7-9 is left to the LLM."""
    if days is None:
        return None
    if days <= 1:
        return "high"
    if days <= 6:
        return "medium"
    if days >= 10:
        return "low"
    return None


def pick(value, allowed, default):
    return value if value in allowed else default


def top_escalation(reasons) -> str:
    rs = set(r for r in reasons if r in ESC_REASONS)
    for r in ESC_REASONS:
        if r in rs:
            return r
    return "none"


# Canonical names for common Indian models, used only when the customer is not in the DB and
# the LLM did not give a "Make Model". Keyword -> canonical.
MODELS = {
    "swift": "Maruti Swift", "dzire": "Maruti Dzire", "baleno": "Maruti Baleno", "brezza": "Maruti Brezza",
    "ertiga": "Maruti Ertiga", "wagon r": "Maruti Wagon R", "wagonr": "Maruti Wagon R", "alto": "Maruti Alto",
    "ciaz": "Maruti Ciaz", "grand vitara": "Maruti Grand Vitara", "fronx": "Maruti Fronx", "xl6": "Maruti XL6",
    "creta": "Hyundai Creta", "venue": "Hyundai Venue", "i20": "Hyundai i20", "verna": "Hyundai Verna",
    "alcazar": "Hyundai Alcazar", "exter": "Hyundai Exter", "grand i10": "Hyundai Grand i10 Nios",
    "nexon": "Tata Nexon", "punch": "Tata Punch", "harrier": "Tata Harrier", "safari": "Tata Safari",
    "tiago": "Tata Tiago", "altroz": "Tata Altroz", "tigor": "Tata Tigor",
    "xuv700": "Mahindra XUV700", "xuv 700": "Mahindra XUV700", "xuv300": "Mahindra XUV300", "thar": "Mahindra Thar",
    "scorpio": "Mahindra Scorpio", "bolero": "Mahindra Bolero",
    "seltos": "Kia Seltos", "sonet": "Kia Sonet", "carens": "Kia Carens",
    "innova": "Toyota Innova Crysta", "fortuner": "Toyota Fortuner", "glanza": "Toyota Glanza",
    "hyryder": "Toyota Urban Cruiser Hyryder", "honda city": "Honda City", "amaze": "Honda Amaze", "elevate": "Honda Elevate",
    "hector": "MG Hector", "astor": "MG Astor", "zs ev": "MG ZS EV", "kushaq": "Skoda Kushaq", "slavia": "Skoda Slavia",
    "taigun": "Volkswagen Taigun", "virtus": "Volkswagen Virtus", "kwid": "Renault Kwid", "magnite": "Nissan Magnite",
}


def model_from_text(text: str) -> str | None:
    low = text.lower()
    hits = [(low.find(k), v) for k, v in MODELS.items() if re.search(r"\b" + re.escape(k) + r"\b", low)]
    return min(hits)[1] if hits else None


# Used only when no LLM answered: keep escalation recall from dropping to zero.
ESC_KEYWORDS = {
    "legal_threat": r"consumer (court|forum)|\blawyer|\badvocate|legal notice|\bFIR\b|police|\bsue\b|वकील|कोर्ट|पुलिस",
    "safety_risk": r"brake(s)? (fail|not working|gone)|spongy|\bsmoke|\bfire\b|unsafe|not safe|accident|stalled|engine (died|band)|धुआं|आग",
    "angry": r"\bcheat|\bfraud|thie(f|ves)|worst|pathetic|bakwas|chor\b|review (dal|post|likh)|google review|1 ?star|one star",
}


def keyword_escalation(text: str) -> str:
    return top_escalation([k for k, rx in ESC_KEYWORDS.items() if re.search(rx, text, re.I)])
