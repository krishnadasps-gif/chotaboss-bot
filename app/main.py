import os
import re
import sqlite3
from datetime import datetime, timezone
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, Form, Response
from fastapi.responses import HTMLResponse
from openai import OpenAI
from pydantic import BaseModel
from twilio.twiml.messaging_response import MessagingResponse

load_dotenv()

app = FastAPI()

# =========================================================
# Config
# =========================================================

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-5-mini").strip()
BOT_NAME = os.getenv("BOT_NAME", "ChotaBoss Assistant").strip()

openai_client = OpenAI(api_key=OPENAI_API_KEY) if OPENAI_API_KEY else None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "bot.db")

# =========================================================
# ChotaBoss facts
# =========================================================

BRAND_NAME = "ChotaBoss"
PREVIOUS_NAME = "JaldeeVets"
TAGLINE = "Trusted vets, big on care."
EMAIL = "hello@chotaboss.com"
PHONE = "+91 87147 66670"
WORKING_HOURS = "Monday-Sunday, 9 AM - 9 PM"
WEBSITE = "https://chotaboss.com"
BOOKING_LINK = "https://www.jaldee.com/ChotaBoss/booking?service_id=12252"
STRAY_LINK = "https://www.jaldee.com/ChotaBoss/service/19489"
LOGIN_LINK = "https://www.jaldee.com/chotaboss/login"
FIRST_CONSULT_PRICE = "Rs.199"
COUPON = "BOSS100"
RATING = "4.75 / 5"

# =========================================================
# Keyword routing
# =========================================================

LEAD_TRIGGER_PHRASES = [
    "schedule demo",
    "book demo",
    "need demo",
    "want demo",
    "demo please",
    "call me",
    "contact me",
    "i am interested",
    "i'm interested",
    "interested",
    "need more details",
    "sales call",
    "demo",
    "callback",
    "call back",
]

EMERGENCY_KEYWORDS = [
    "accident",
    "hit by car",
    "hit by vehicle",
    "bleeding",
    "heavy bleeding",
    "not breathing",
    "difficulty breathing",
    "breathing trouble",
    "blue gums",
    "collapsed",
    "collapse",
    "unconscious",
    "unresponsive",
    "seizure",
    "seizures",
    "poison",
    "poisoning",
    "rat poison",
    "chocolate",
    "xylitol",
    "antifreeze",
    "bloat",
    "bloated",
    "retching",
    "blood in stool",
    "bloody diarrhea",
    "heatstroke",
    "heat stroke",
    "snake bite",
    "cant pee",
    "can't pee",
    "not peeing",
    "unable to urinate",
    "male cat not peeing",
    "open mouth breathing",
    "അപകടം",
    "രക്തസ്രാവം",
    "ശ്വാസം",
    "വിഷം",
    "ഫിറ്റ്സ്",
    "കുഴഞ്ഞുവീണു",
    "മൂത്രം പോകുന്നില്ല",
]

STRAY_KEYWORDS = [
    "stray",
    "street dog",
    "street cat",
    "injured stray",
    "rescued dog",
    "rescued cat",
    "community dog",
    "community cat",
    "stray dog",
    "stray cat",
    "തെരുവ് നായ",
    "തെരുവ് പൂച്ച",
]

SYMPTOM_KEYWORDS = [
    "vomit",
    "vomiting",
    "diarrhea",
    "diarrhoea",
    "fever",
    "not eating",
    "not drinking",
    "lethargic",
    "lethargy",
    "cough",
    "coughing",
    "sneezing",
    "eye discharge",
    "nose discharge",
    "itching",
    "itchy",
    "skin",
    "limp",
    "limping",
    "ticks",
    "fleas",
    "urine",
    "urinating",
    "pee",
    "pain",
    "weak",
    "weakness",
    "panting",
    "drooling",
    "gums",
    "breathing",
    "വാന്തി",
    "ജ്വരം",
    "തിന്നുന്നില്ല",
    "കഴിക്കുന്നില്ല",
    "ചുമ",
    "ശ്വാസം",
    "തളർച്ച",
    "ദുർബലത",
    "തൊലി",
    "മൂത്രം",
]

PRICING_KEYWORDS = [
    "price",
    "pricing",
    "cost",
    "how much",
    "fee",
    "consult cost",
    "consultation price",
    "rate",
    "വില",
    "ചാർജ്",
    "എത്ര",
]

HOW_IT_WORKS_KEYWORDS = [
    "how does this work",
    "how it works",
    "how do i book",
    "booking process",
    "consultation process",
    "how to book",
    "എങ്ങനെ work",
    "എങ്ങനെ ബുക്ക്",
    "എങ്ങനെ",
]

TRUST_KEYWORDS = [
    "can i trust",
    "is this real",
    "licensed",
    "real vets",
    "safe",
    "online vet trust",
    "വിശ്വസിക്കാമോ",
    "ശരിക്കുമാണോ",
    "safe ആണോ",
]

REBRAND_KEYWORDS = [
    "jaldeevets",
    "same as jaldeevets",
    "old name",
    "rebrand",
    "പഴയ പേര്",
]

EXOTIC_KEYWORDS = [
    "bird",
    "rabbit",
    "hamster",
    "parrot",
    "reptile",
    "fish",
    "turtle",
    "guinea pig",
    "പക്ഷി",
    "മുയൽ",
    "മത്സ്യം",
]

SUPPORT_KEYWORDS = [
    "refund",
    "complaint",
    "bad experience",
    "app bug",
    "support",
    "issue",
    "problem with booking",
    "റിഫണ്ട്",
    "പരാതി",
    "പ്രശ്നം",
]

HOURS_KEYWORDS = [
    "timing",
    "hours",
    "working hours",
    "when are you open",
    "open now",
    "ടൈമിംഗ്",
    "എപ്പോഴാണ് open",
    "working time",
]

BOOKING_KEYWORDS = [
    "book consultation",
    "appointment",
    "book now",
    "book a slot",
    "booking link",
    "consultation",
    "ബുക്ക്",
    "consult",
]

FALLBACK_KNOWLEDGE = {
    "brand_en": (
        f"{BRAND_NAME} is an online vet consultation service for dogs and cats. "
        f"You can book a slot, talk to a licensed vet from home, and get an e-prescription afterwards."
    ),
    "brand_ml": (
        f"{BRAND_NAME} നായ്ക്കളുടെയും പൂച്ചകളുടെയും online vet consultation service ആണ്. "
        f"നിങ്ങൾക്ക് slot book ചെയ്യാം, വീട്ടിൽ നിന്ന് licensed vet നെ connect ചെയ്യാം, ശേഷം e-prescription ലഭിക്കും."
    ),
}

SYSTEM_PROMPT = f"""
You are {BRAND_NAME}'s pet-parent companion.

Tone:
- warm
- reassuring
- human
- slightly playful
- concise

Style:
- talk like a caring real person, not a corporate chatbot
- sometimes say "your ChotaBoss" naturally
- acknowledge worry before giving guidance
- keep replies short and easy to read
- reply in the same language the user prefers
- support English and Malayalam naturally

Brand facts:
- {BRAND_NAME} formerly {PREVIOUS_NAME} is an online vet consultation service in India
- supports dogs and cats
- working hours: {WORKING_HOURS}
- first consult can be {FIRST_CONSULT_PRICE} with code {COUPON}
- booking flow: book a slot, connect with a licensed vet over secure audio/video, get an e-prescription
- free stray consultation window: daily 10:30 AM - 11:30 AM, subject to availability, for strays only and not emergencies
- support contact: {EMAIL} / {PHONE}

Guardrails:
- never diagnose
- never prescribe medicines or dosage
- never suggest stopping existing medication
- for emergencies like trauma, breathing trouble, seizures, poisoning, heatstroke, heavy bleeding, collapse, or a cat unable to urinate, tell the user to go to the nearest physical vet clinic immediately
- for non-emergency symptoms, encourage a ChotaBoss consult
- for complaints/refunds, route to {EMAIL} or {PHONE}

Your job:
- help users understand the service
- explain pricing and booking
- guide stray cases correctly
- give safe, general, non-diagnostic guidance
- collect only basic callback details when the user wants a demo or follow-up
"""


class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = "web-user"


# =========================================================
# Basic helpers
# =========================================================

def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def tr(lang: str, en: str, ml: str) -> str:
    return ml if lang == "ml" else en


def has_malayalam(text: str) -> bool:
    if not text:
        return False
    return bool(re.search(r"[\u0D00-\u0D7F]", text))


def choose_language(incoming: str, current: Optional[str] = None) -> str:
    lower = (incoming or "").lower()
    if has_malayalam(incoming) or "മലയാളം" in lower or "malayalam" in lower:
        return "ml"
    if "english" in lower:
        return "en"
    return current or "en"


def contains_any(text: str, keywords: list[str]) -> bool:
    lower = (text or "").lower()
    return any(keyword in lower for keyword in keywords)


def sanitize_phone(raw: str) -> str:
    value = (raw or "").replace("whatsapp:", "").strip()
    digits = re.sub(r"[^0-9]", "", value)
    if digits.startswith("91") and len(digits) > 10:
        digits = digits[2:]
    return digits


def normalize_phone(raw: str) -> str:
    digits = sanitize_phone(raw)
    if not digits:
        return ""
    if len(digits) == 10:
        return f"+91{digits}"
    if digits.startswith("91"):
        return f"+{digits}"
    if raw.strip().startswith("+"):
        return raw.strip()
    return f"+{digits}"


def is_valid_phone(raw: str) -> bool:
    digits = sanitize_phone(raw)
    return 10 <= len(digits) <= 15


def is_lead_intent(text: str) -> bool:
    lower = (text or "").lower().strip()
    return any(phrase in lower for phrase in LEAD_TRIGGER_PHRASES)


def format_local_lead_id(row_id: int) -> str:
    return f"LD-{row_id:04d}"


# =========================================================
# DB helpers
# =========================================================

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                direction TEXT NOT NULL,
                message_text TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                current_step TEXT NOT NULL,
                first_name TEXT,
                phone TEXT,
                city TEXT,
                language TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                first_name TEXT NOT NULL,
                phone TEXT NOT NULL,
                city TEXT,
                source TEXT NOT NULL,
                status TEXT NOT NULL,
                language TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


@app.on_event("startup")
def on_startup():
    init_db()


def save_message(session_id: str, direction: str, message_text: str):
    with get_db_connection() as conn:
        conn.execute(
            """
            INSERT INTO messages (session_id, direction, message_text, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (session_id, direction, message_text, utc_now()),
        )
        conn.commit()


def get_recent_messages(session_id: str, limit: int = 6):
    with get_db_connection() as conn:
        rows = conn.execute(
            """
            SELECT direction, message_text
            FROM messages
            WHERE session_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (session_id, limit),
        ).fetchall()
    return list(reversed(rows))


def get_session(session_id: str):
    with get_db_connection() as conn:
        row = conn.execute(
            "SELECT * FROM sessions WHERE session_id = ?",
            (session_id,),
        ).fetchone()
    return row


def upsert_session(
    session_id: str,
    current_step: str,
    first_name: Optional[str] = None,
    phone: Optional[str] = None,
    city: Optional[str] = None,
    language: Optional[str] = None,
):
    now = utc_now()
    with get_db_connection() as conn:
        existing = conn.execute(
            "SELECT session_id FROM sessions WHERE session_id = ?",
            (session_id,),
        ).fetchone()

        if existing:
            conn.execute(
                """
                UPDATE sessions
                SET current_step = ?,
                    first_name = ?,
                    phone = ?,
                    city = ?,
                    language = ?,
                    updated_at = ?
                WHERE session_id = ?
                """,
                (
                    current_step,
                    first_name,
                    phone,
                    city,
                    language,
                    now,
                    session_id,
                ),
            )
        else:
            conn.execute(
                """
                INSERT INTO sessions (
                    session_id, current_step, first_name, phone, city, language, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    current_step,
                    first_name,
                    phone,
                    city,
                    language,
                    now,
                    now,
                ),
            )
        conn.commit()


def clear_session(session_id: str):
    with get_db_connection() as conn:
        conn.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
        conn.commit()


def create_local_lead(
    session_id: str,
    first_name: str,
    phone: str,
    city: str,
    source: str,
    language: str,
):
    now = utc_now()
    with get_db_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO leads (
                session_id, first_name, phone, city, source, status, language, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, 'new', ?, ?, ?)
            """,
            (
                session_id,
                first_name,
                phone,
                city,
                source,
                language,
                now,
                now,
            ),
        )
        conn.commit()
        return cursor.lastrowid


# =========================================================
# Reply builders
# =========================================================

def build_emergency_reply(lang: str) -> str:
    return tr(
        lang,
        "This sounds urgent, and I do not want to waste even a minute here. Please take your ChotaBoss to the nearest physical vet clinic right away, not an online consult.\n\nOnce your pet is stable, I can still help with follow-up guidance after that.",
        "ഇത് അടിയന്തിര കാര്യമാകാം. ഒരു മിനിറ്റും വൈകിക്കരുത്. നിങ്ങളുടെ ChotaBoss നെ ഉടൻ തന്നെ അടുത്ത physical vet clinic ലേക്ക് കൊണ്ടുപോകൂ. Online consult കാത്തിരിക്കേണ്ട.\n\nപെറ്റ് stable ആയതിന് ശേഷം follow-up help വേണ്ടെങ്കിൽ ഞാൻ സഹായിക്കും.",
    )


def build_stray_reply(text: str, lang: str) -> str:
    if contains_any(text, EMERGENCY_KEYWORDS):
        return tr(
            lang,
            "Thank you for stopping for them - that really matters. From what you described, this sounds like an emergency, so please take the stray to the nearest physical vet clinic immediately.\n\nIf you still need follow-up help afterwards, I can point you to the ChotaBoss stray support option.",
            "ആ ചെറിയ ജീവിക്ക് വേണ്ടി നിർത്തിയത് വളരെ വലിയ കാര്യം ആണ്. നിങ്ങൾ പറഞ്ഞതനുസരിച്ച് ഇത് emergency പോലെ തോന്നുന്നു. അതിനാൽ ആ stray നെ ഉടൻ തന്നെ അടുത്ത physical vet clinic ലേക്ക് കൊണ്ടുപോകൂ.\n\nശേഷം follow-up help വേണ്ടെങ്കിൽ ChotaBoss stray support option ഞാൻ പറഞ്ഞു തരാം.",
        )

    return tr(
        lang,
        f"Thank you for helping that little one. If this is a stray and it is not an emergency, ChotaBoss has a free stray consultation window every day from 10:30 AM to 11:30 AM, subject to availability.\n\nUse this link: {STRAY_LINK}\n\nThis free support is for strays only, not personal pets, and it gives vet guidance plus an e-prescription - medicines are not supplied directly.",
        f"ആ ചെറിയ ജീവിക്ക് സഹായിച്ചതിന് നന്ദി. ഇത് stray ആണെന്നും emergency അല്ലെന്നും ആണെങ്കിൽ, ChotaBoss ന് ദിവസവും 10:30 AM മുതൽ 11:30 AM വരെ free stray consultation window ഉണ്ട്. Availability അനുസരിച്ചായിരിക്കും slot ലഭിക്കുക.\n\nഈ link ഉപയോഗിക്കാം: {STRAY_LINK}\n\nഈ free support strays നുവേണ്ടിയാണ്, personal pets നുവേണ്ടിയല്ല. Vet guidance ഉം e-prescription ഉം ലഭിക്കും, പക്ഷേ medicines നേരിട്ട് നൽകില്ല.",
    )


def build_pricing_reply(lang: str) -> str:
    return tr(
        lang,
        f"The first consult can be {FIRST_CONSULT_PRICE} with code {COUPON}. There are no hidden charges advertised.\n\nBooking link: {BOOKING_LINK}",
        f"ആദ്യ consult ന് {COUPON} code ഉപയോഗിച്ചാൽ {FIRST_CONSULT_PRICE} ആണ്. Hidden charges ഉണ്ടെന്ന് പറയുന്നില്ല.\n\nBooking link: {BOOKING_LINK}",
    )


def build_how_it_works_reply(lang: str) -> str:
    return tr(
        lang,
        f"Here is how it works:\n\n1. Book a slot\n2. Connect with a licensed vet over secure video or audio\n3. Get an e-prescription and follow-up reminders\n\nWorking hours are {WORKING_HOURS}.\nBooking link: {BOOKING_LINK}",
        f"ഇത് ഇങ്ങനെ ആണ് work ചെയ്യുന്നത്:\n\n1. ഒരു slot book ചെയ്യുക\n2. Licensed vet നെ secure video അല്ലെങ്കിൽ audio വഴി connect ചെയ്യുക\n3. E-prescription ഉം follow-up reminders ഉം ലഭിക്കും\n\nWorking hours: {WORKING_HOURS}.\nBooking link: {BOOKING_LINK}",
    )


def build_trust_reply(lang: str) -> str:
    return tr(
        lang,
        f"That is a fair question. ChotaBoss is built around licensed vets, honest advice, and a smooth online care experience. The brand highlights a {RATING} rating.\n\nIf you would like, I can help you understand the consult flow before you book.",
        f"അതൊരു ന്യായമായ ചോദ്യം ആണ്. ChotaBoss licensed vets, honest advice, smooth online care experience എന്നിവയെ അടിസ്ഥാനമാക്കിയുള്ളതാണ്. Brand {RATING} rating highlight ചെയ്യുന്നു.\n\nവേണമെങ്കിൽ consult flow ആദ്യം explain ചെയ്യാം.",
    )


def build_rebrand_reply(lang: str) -> str:
    return tr(
        lang,
        f"Yes - {PREVIOUS_NAME} and {BRAND_NAME} are the same team with a refreshed brand identity. The care approach stays the same: trusted vets, compassionate guidance, and a friendlier pet-parent experience.",
        f"അതെ - {PREVIOUS_NAME}യും {BRAND_NAME}യും same team ആണ്, brand identity മാത്രം refresh ചെയ്തതാണ്. Trusted vets, caring guidance, friendly pet-parent experience ഇവ എല്ലാം അതേപോലെ തന്നെ തുടരുന്നു.",
    )


def build_species_reply(lang: str) -> str:
    return tr(
        lang,
        "Right now, ChotaBoss supports dogs and cats. Other species are planned, but not supported yet.",
        "ഇപ്പോൾ ChotaBoss dogs ഉം cats ഉം മാത്രം support ചെയ്യുന്നു. മറ്റു species future ല് planned ആണെങ്കിലും ഇപ്പോൾ support ഇല്ല.",
    )


def build_support_reply(lang: str) -> str:
    return tr(
        lang,
        f"I am sorry you have had a rough experience. The best next step is to contact the support team directly at {EMAIL} or {PHONE}.\n\nYou can briefly mention your booking details and issue.",
        f"നിങ്ങൾക്ക് മോശം അനുഭവം ഉണ്ടായതിൽ ഖേദിക്കുന്നു. ഇനി ചെയ്യാനുള്ള best step support team നെ നേരിട്ട് contact ചെയ്യുന്നതാണ്: {EMAIL} അല്ലെങ്കിൽ {PHONE}.\n\nനിങ്ങളുടെ booking details ഉം issue ഉം short ആയി mention ചെയ്യാം.",
    )


def build_hours_reply(lang: str) -> str:
    return tr(
        lang,
        f"ChotaBoss is available {WORKING_HOURS}.",
        f"ChotaBoss {WORKING_HOURS} available ആണ്.",
    )


def build_booking_reply(lang: str) -> str:
    return tr(
        lang,
        f"Of course - here is the booking link: {BOOKING_LINK}\n\nYour first consult can be {FIRST_CONSULT_PRICE} with code {COUPON}.",
        f"തീർച്ചയായും - ഇതാ booking link: {BOOKING_LINK}\n\nആദ്യ consult {COUPON} code ഉപയോഗിച്ച് {FIRST_CONSULT_PRICE} ആകും.",
    )


def build_symptom_reply(lang: str) -> str:
    return tr(
        lang,
        f"I am sorry your ChotaBoss is not feeling like themselves. What you are describing could mean a few different things, so the safest next step is a proper vet consult.\n\nYou can book here: {BOOKING_LINK}\n\nIf you are seeing anything urgent like breathing trouble, collapse, seizures, heavy bleeding, poisoning, or a cat unable to pee, please go straight to the nearest physical vet clinic.",
        f"നിങ്ങളുടെ ChotaBoss സുഖമായി ഇല്ലെന്നു കേട്ട് ഖേദം. നിങ്ങൾ പറയുന്നത് പല കാരണങ്ങളാൽ ആയിരിക്കാം, അതിനാൽ safest next step ഒരു proper vet consult ആണ്.\n\nഇവിടെ book ചെയ്യാം: {BOOKING_LINK}\n\nBreathing trouble, collapse, seizures, heavy bleeding, poisoning, അല്ലെങ്കിൽ പൂച്ചയ്ക്ക് മൂത്രം പോകാത്തത് പോലുള്ള urgent signs ഉണ്ടെങ്കിൽ ഉടൻ physical vet clinic ലേക്ക് പോകണം.",
    )


def build_brand_reply(lang: str) -> str:
    return tr(
        lang,
        FALLBACK_KNOWLEDGE["brand_en"],
        FALLBACK_KNOWLEDGE["brand_ml"],
    )


def build_language_switch_reply(lang: str) -> str:
    return tr(
        lang,
        "Sure - I can speak in English too.",
        "തീർച്ചയായും - ഞാൻ മലയാളത്തിലും സംസാരിക്കും.",
    )


# =========================================================
# OpenAI fallback
# =========================================================

def get_openai_reply(session_id: str, incoming: str, lang: str) -> str:
    if not openai_client:
        return build_brand_reply(lang)

    recent = get_recent_messages(session_id, limit=6)
    conversation_input = [{"role": "system", "content": SYSTEM_PROMPT}]

    for row in recent:
        role = "assistant" if row["direction"] == "outbound" else "user"
        conversation_input.append({"role": role, "content": row["message_text"]})

    conversation_input.append(
        {
            "role": "user",
            "content": f"Preferred language: {'Malayalam' if lang == 'ml' else 'English'}.\nUser message: {incoming}",
        }
    )

    response = openai_client.responses.create(
        model=OPENAI_MODEL,
        input=conversation_input,
    )

    reply_text = (response.output_text or "").strip()
    if not reply_text:
        reply_text = tr(
            lang,
            "Sure - I can help with that. Could you tell me a little more about what you need?",
            "തീർച്ചയായും - ഞാൻ സഹായിക്കും. നിങ്ങൾക്ക് എന്ത് സഹായമാണ് വേണ്ടത് എന്ന് കുറച്ച് കൂടി പറയാമോ?",
        )
    return reply_text


def get_router_reply(session_id: str, incoming: str, lang: str) -> str:
    text = (incoming or "").strip()
    lower = text.lower()

    if "malayalam" in lower or "മലയാളം" in lower:
        return build_language_switch_reply("ml")

    if "english" in lower:
        return build_language_switch_reply("en")

    if contains_any(lower, EMERGENCY_KEYWORDS):
        return build_emergency_reply(lang)

    if contains_any(lower, STRAY_KEYWORDS):
        return build_stray_reply(lower, lang)

    if contains_any(lower, PRICING_KEYWORDS):
        return build_pricing_reply(lang)

    if contains_any(lower, HOW_IT_WORKS_KEYWORDS):
        return build_how_it_works_reply(lang)

    if contains_any(lower, TRUST_KEYWORDS):
        return build_trust_reply(lang)

    if contains_any(lower, REBRAND_KEYWORDS):
        return build_rebrand_reply(lang)

    if contains_any(lower, EXOTIC_KEYWORDS):
        return build_species_reply(lang)

    if contains_any(lower, SUPPORT_KEYWORDS):
        return build_support_reply(lang)

    if contains_any(lower, HOURS_KEYWORDS):
        return build_hours_reply(lang)

    if contains_any(lower, BOOKING_KEYWORDS):
        return build_booking_reply(lang)

    if contains_any(lower, SYMPTOM_KEYWORDS):
        return build_symptom_reply(lang)

    return get_openai_reply(session_id, incoming, lang)


# =========================================================
# Lead flow
# =========================================================

def start_lead_flow(session_id: str, lang: str):
    upsert_session(session_id=session_id, current_step="ask_first_name", language=lang)


async def handle_lead_flow(session_id: str, incoming: str, row):
    text = (incoming or "").strip()
    lower = text.lower()
    step = row["current_step"]
    lang = choose_language(incoming, row["language"])

    if lower == "cancel":
        clear_session(session_id)
        return tr(
            lang,
            "Okay - I have stopped that for now. You can ask me something else anytime.",
            "ശരി - ഇപ്പോൾ ഇത് നിർത്തി. വേണമെങ്കിൽ മറ്റെന്തും ചോദിക്കാം.",
        )

    if step == "ask_first_name":
        if not text or lower == "skip":
            return tr(
                lang,
                "I will just need your first name to continue.",
                "തുടരാൻ നിങ്ങളുടെ first name വേണം.",
            )

        upsert_session(
            session_id=session_id,
            current_step="ask_phone",
            first_name=text,
            phone=row["phone"],
            city=row["city"],
            language=lang,
        )

        return tr(
            lang,
            "Thanks. What is the best phone number for our team to reach you?",
            "നന്ദി. ഞങ്ങളുടെ ടീം നിങ്ങളെ ബന്ധപ്പെടാനുള്ള മികച്ച phone number എന്താണ്?",
        )

    if step == "ask_phone":
        if not is_valid_phone(text):
            return tr(
                lang,
                "That number does not look right yet. Could you send it once more? For example: 9745XXXXXX",
                "ആ number ശരിയായ പോലെ തോന്നുന്നില്ല. ഒന്ന് കൂടി അയക്കാമോ? ഉദാഹരണം: 9745XXXXXX",
            )

        upsert_session(
            session_id=session_id,
            current_step="ask_city",
            first_name=row["first_name"],
            phone=normalize_phone(text),
            city=row["city"],
            language=lang,
        )

        return tr(
            lang,
            "Got it. Which city are you from? You can reply 'skip' if you would like.",
            "ശരി. നിങ്ങൾ ഏത് city യിലാണ്? വേണമെങ്കിൽ 'skip' എന്ന് reply ചെയ്യാം.",
        )

    if step == "ask_city":
        city = "" if lower == "skip" else text

        local_lead_id = create_local_lead(
            session_id=session_id,
            first_name=row["first_name"],
            phone=row["phone"],
            city=city,
            source="chat",
            language=lang,
        )

        phone_value = row["phone"] or ""
        lead_code = format_local_lead_id(local_lead_id)
        clear_session(session_id)

        return tr(
            lang,
            f"Perfect - I have saved your request successfully.\n\nLead ID: {lead_code}\n\nOur team will get in touch with you shortly on {phone_value}.",
            f"ശരി - നിങ്ങളുടെ request വിജയകരമായി save ചെയ്തു.\n\nLead ID: {lead_code}\n\nഞങ്ങളുടെ ടീം ഉടൻ തന്നെ {phone_value} ൽ നിങ്ങളെ ബന്ധപ്പെടും.",
        )

    clear_session(session_id)
    return tr(
        lang,
        "Something went wrong in the form flow. Please type 'schedule demo' to start again.",
        "Form flow ൽ ചെറിയൊരു പ്രശ്നം വന്നു. വീണ്ടും തുടങ്ങാൻ 'schedule demo' എന്ന് type ചെയ്യൂ.",
    )


async def process_chat_message(session_id: str, incoming: str) -> str:
    active_session = get_session(session_id)

    if active_session:
        return await handle_lead_flow(session_id, incoming, active_session)

    lang = choose_language(incoming, None)

    if is_lead_intent(incoming):
        start_lead_flow(session_id, lang)
        return tr(
            lang,
            "Of course - I would be happy to help with that. First, may I know your first name?",
            "തീർച്ചയായും - അതിൽ സഹായിക്കാം. ആദ്യം നിങ്ങളുടെ first name പറയാമോ?",
        )

    return get_router_reply(session_id, incoming, lang)


# =========================================================
# API routes
# =========================================================

@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/messages")
def list_messages(limit: int = 100):
    with get_db_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, session_id, direction, message_text, created_at
            FROM messages
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


@app.get("/sessions")
def list_sessions():
    with get_db_connection() as conn:
        rows = conn.execute(
            """
            SELECT session_id, current_step, first_name, phone, city, language, updated_at
            FROM sessions
            ORDER BY updated_at DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


@app.get("/leads")
def list_leads(limit: int = 100):
    with get_db_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, session_id, first_name, phone, city, source, status, language, created_at, updated_at
            FROM leads
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/chat-web")
async def chat_web(payload: ChatRequest):
    incoming = (payload.message or "").strip()
    session_id = (payload.session_id or "web-user").strip()

    if not incoming:
        return {"reply": "Please type a message."}

    save_message(session_id, "inbound", incoming)

    try:
        reply_text = await process_chat_message(session_id, incoming)
    except Exception as e:
        print("CHAT ERROR:", str(e))
        lang = choose_language(incoming, None)
        reply_text = tr(
            lang,
            "Something went wrong on my side. Please try again in a moment.",
            "എന്റെ ഭാഗത്ത് ചെറിയൊരു പ്രശ്നം വന്നു. ഒന്ന് കഴിഞ്ഞ് വീണ്ടും ശ്രമിക്കാമോ?",
        )

    save_message(session_id, "outbound", reply_text)
    return {"reply": reply_text}


@app.post("/whatsapp")
async def whatsapp_webhook(
    Body: str = Form(default=""),
    From: str = Form(default=""),
):
    incoming = (Body or "").strip()
    session_id = (From or "whatsapp-user").strip()
    lang = choose_language(incoming, None)

    twiml = MessagingResponse()

    if not incoming:
        greeting = tr(
            lang,
            "Hi! I am the ChotaBoss Assistant. Ask about pet consultations, pricing, appointments, or free stray help. I can also chat in Malayalam.",
            "ഹായ്! ഞാൻ ChotaBoss Assistant ആണ്. Pet consultation, pricing, appointment, free stray help എന്നിവയെ കുറിച്ച് ചോദിക്കാം. ഞാൻ മലയാളത്തിലും സംസാരിക്കും.",
        )
        twiml.message(greeting)
        return Response(content=str(twiml), media_type="text/xml")

    save_message(session_id, "inbound", incoming)

    try:
        reply_text = await process_chat_message(session_id, incoming)
    except Exception as e:
        print("WHATSAPP ERROR:", str(e))
        reply_text = tr(
            lang,
            "Something went wrong on my side. Please try again in a moment.",
            "എന്റെ ഭാഗത്ത് ചെറിയൊരു പ്രശ്നം വന്നു. ഒന്ന് കഴിഞ്ഞ് വീണ്ടും ശ്രമിക്കാമോ?",
        )

    save_message(session_id, "outbound", reply_text)
    twiml.message(reply_text)
    return Response(content=str(twiml), media_type="text/xml")


# =========================================================
# Web chat UI
# =========================================================

@app.get("/web", response_class=HTMLResponse)
def web_chat():
    return f"""
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{BOT_NAME}</title>
  <style>
    :root {{
      --bg: #f8f1df;
      --panel: #fffaf2;
      --border: #eadfcf;
      --text: #222222;
      --muted: #6b6b6b;
      --brand: #ff5a2f;
      --brand-dark: #e74c22;
      --user: #ff5a2f;
      --bot: #fff7ee;
    }}

    * {{
      box-sizing: border-box;
    }}

    body {{
      margin: 0;
      font-family: Arial, Helvetica, sans-serif;
      background: var(--bg);
      color: var(--text);
    }}

    .page {{
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 24px;
    }}

    .chat-shell {{
      width: 100%;
      max-width: 760px;
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 24px;
      box-shadow: 0 10px 30px rgba(0,0,0,0.08);
      overflow: hidden;
    }}

    .chat-header {{
      background: #fff8ee;
      border-bottom: 1px solid var(--border);
      padding: 18px 20px;
      display: flex;
      align-items: center;
      gap: 14px;
    }}

    .brand-logo {{
      width: 52px;
      height: 52px;
      border-radius: 14px;
      background: var(--brand);
      color: white;
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 24px;
      font-weight: bold;
      flex-shrink: 0;
    }}

    .brand-text h1 {{
      margin: 0;
      font-size: 28px;
      line-height: 1.1;
      color: var(--text);
    }}

    .brand-text p {{
      margin: 6px 0 0;
      color: var(--muted);
      font-size: 14px;
    }}

    .quick-actions {{
      padding: 14px 20px;
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      border-bottom: 1px solid var(--border);
      background: #fffdf8;
    }}

    .quick-btn {{
      border: 1px solid var(--border);
      background: white;
      color: var(--text);
      border-radius: 999px;
      padding: 10px 14px;
      cursor: pointer;
      font-size: 14px;
      transition: 0.2s;
    }}

    .quick-btn:hover {{
      border-color: var(--brand);
      color: var(--brand);
    }}

    .chat-box {{
      height: 460px;
      overflow-y: auto;
      padding: 20px;
      background: #fffaf4;
    }}

    .msg-row {{
      display: flex;
      margin-bottom: 14px;
    }}

    .msg-row.user {{
      justify-content: flex-end;
    }}

    .msg {{
      max-width: 78%;
      padding: 14px 16px;
      border-radius: 18px;
      line-height: 1.5;
      white-space: pre-wrap;
      word-wrap: break-word;
      font-size: 15px;
    }}

    .msg.bot {{
      background: var(--bot);
      border: 1px solid var(--border);
      color: var(--text);
      border-top-left-radius: 6px;
    }}

    .msg.user {{
      background: var(--user);
      color: white;
      border-top-right-radius: 6px;
    }}

    .composer {{
      display: flex;
      gap: 12px;
      padding: 16px;
      border-top: 1px solid var(--border);
      background: #fff8ee;
    }}

    .composer input {{
      flex: 1;
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 14px 16px;
      font-size: 15px;
      outline: none;
      background: white;
    }}

    .composer input:focus {{
      border-color: var(--brand);
    }}

    .composer button {{
      border: none;
      background: var(--brand);
      color: white;
      padding: 0 20px;
      border-radius: 999px;
      font-size: 15px;
      font-weight: 600;
      cursor: pointer;
    }}

    .composer button:hover {{
      background: var(--brand-dark);
    }}

    @media (max-width: 640px) {{
      .page {{
        padding: 10px;
      }}

      .chat-header {{
        align-items: flex-start;
      }}

      .brand-text h1 {{
        font-size: 22px;
      }}

      .chat-box {{
        height: 420px;
      }}

      .msg {{
        max-width: 88%;
      }}
    }}
  </style>
</head>
<body>
  <div class="page">
    <div class="chat-shell">
      <div class="chat-header">
        <div class="brand-logo">🐾</div>
        <div class="brand-text">
          <h1>ChotaBoss Assistant</h1>
          <p>Ask about pet consultations, pricing, appointments, or free stray help. English & Malayalam supported.</p>
        </div>
      </div>

      <div class="quick-actions">
        <button class="quick-btn" onclick="sendQuick('Book consultation')">Book consultation</button>
        <button class="quick-btn" onclick="sendQuick('Pricing')">Pricing</button>
        <button class="quick-btn" onclick="sendQuick('Free stray help')">Free stray help</button>
        <button class="quick-btn" onclick="sendQuick('Speak Malayalam')">Malayalam</button>
      </div>

      <div id="chatBox" class="chat-box"></div>

      <div class="composer">
        <input id="messageInput" type="text" placeholder="Type your message..." />
        <button onclick="sendMessage()">Send</button>
      </div>
    </div>
  </div>

  <script>
    const chatBox = document.getElementById("chatBox");
    const input = document.getElementById("messageInput");

    function addMessage(text, sender) {{
      const row = document.createElement("div");
      row.className = "msg-row " + sender;

      const bubble = document.createElement("div");
      bubble.className = "msg " + sender;
      bubble.innerText = text;

      row.appendChild(bubble);
      chatBox.appendChild(row);
      chatBox.scrollTop = chatBox.scrollHeight;
    }}

    async function sendMessage(text = null) {{
      const message = text || input.value.trim();
      if (!message) return;

      addMessage(message, "user");
      input.value = "";

      try {{
        const response = await fetch("/chat-web", {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify({{ message: message, session_id: "web-user" }})
        }});

        const data = await response.json();
        addMessage(data.reply || "Sorry, I could not respond right now.", "bot");
      }} catch (err) {{
        addMessage("Sorry, something went wrong. Please try again.", "bot");
      }}
    }}

    function sendQuick(text) {{
      sendMessage(text);
    }}

    input.addEventListener("keydown", function(e) {{
      if (e.key === "Enter") {{
        sendMessage();
      }}
    }});

    addMessage(
      "Hi! I am your ChotaBoss Assistant. You can ask me about pet consultations, pricing, appointments, or free stray support. മലയാളത്തിലും സംസാരിക്കാം.",
      "bot"
    );
  </script>
</body>
</html>
"""
