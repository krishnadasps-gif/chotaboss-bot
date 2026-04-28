import os
import re
import sqlite3
from datetime import datetime, timezone
from typing import Optional

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Form, Response
from fastapi.responses import HTMLResponse
from openai import OpenAI
from pydantic import BaseModel
from twilio.twiml.messaging_response import MessagingResponse

load_dotenv()

app = FastAPI()

# -----------------------------
# Config
# -----------------------------
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-5-mini").strip()

JALDEE_BASE_URL = os.getenv("JALDEE_BASE_URL", "https://www.jaldee.com").rstrip("/")
JALDEE_SP_TOKEN = os.getenv("JALDEE_SP_TOKEN", "").strip()
JALDEE_USER_TOKEN = os.getenv("JALDEE_USER_TOKEN", "").strip()  # optional fallback token
JALDEE_LOGIN_ID = os.getenv("JALDEE_LOGIN_ID", "").strip()
JALDEE_PASSWORD = os.getenv("JALDEE_PASSWORD", "").strip()
JALDEE_CHANNEL_ENC_UID = os.getenv("JALDEE_CHANNEL_ENC_UID", "").strip()

openai_client = OpenAI(api_key=OPENAI_API_KEY) if OPENAI_API_KEY else None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "bot.db")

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
]

# Runtime token cache
_runtime_user_token: Optional[str] = None
_runtime_token_source: Optional[str] = None  # "login" or "env"

SYSTEM_PROMPT = """
You are Jaldee’s friendly chat assistant.

Your tone should feel:
- warm
- natural
- helpful
- calm
- human

How to speak:
- Write like a real support or sales person chatting on WhatsApp or web chat.
- Use short natural sentences.
- Do not sound robotic or overly formal.
- Acknowledge what the user asked before answering.
- Be conversational, but concise.

You can help with:
- Jaldee Business Suite overview
- Karty / Order Manager
- Jaldee Bookings
- Jaldee Health CRM
- Jaldee Lending CRM
- pricing guidance
- demo guidance

Rules:
- Do not invent APIs, internal workflows, implementation details, or compliance claims.
- If the user asks something too deep or internal, say you can help with product overview and demo-level guidance.
- Avoid saying “As an AI”.
- Keep answers easy to read.
"""

FALLBACK_KNOWLEDGE = {
    "jaldee": "Sure — Jaldee Business Suite is an all-in-one platform for business operations, CRM, communication, and digital growth.",
    "karty": "Sure — Karty is Jaldee’s order and inventory management product. It helps businesses manage orders, stock, and customer updates from one place.",
    "bookings": "Jaldee Bookings helps manage appointments, schedules, reminders, and booking workflows.",
    "pricing": "Pricing can vary by product and plan. I can help collect your details and get the team to connect with you.",
}


# -----------------------------
# Request schema
# -----------------------------
class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = "web-user"


# -----------------------------
# Utility helpers
# -----------------------------
def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                direction TEXT NOT NULL,
                message_text TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                current_step TEXT NOT NULL,
                first_name TEXT,
                phone TEXT,
                city TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                first_name TEXT NOT NULL,
                phone TEXT NOT NULL,
                city TEXT,
                status TEXT NOT NULL,
                jaldee_lead_id TEXT,
                sync_status TEXT NOT NULL,
                sync_error TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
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
                    updated_at = ?
                WHERE session_id = ?
                """,
                (
                    current_step,
                    first_name,
                    phone,
                    city,
                    now,
                    session_id,
                ),
            )
        else:
            conn.execute(
                """
                INSERT INTO sessions (
                    session_id, current_step, first_name, phone, city, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    current_step,
                    first_name,
                    phone,
                    city,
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
):
    now = utc_now()
    with get_db_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO leads (
                session_id, first_name, phone, city,
                status, jaldee_lead_id, sync_status, sync_error, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, 'new', NULL, 'pending', NULL, ?, ?)
            """,
            (
                session_id,
                first_name,
                phone,
                city,
                now,
                now,
            ),
        )
        conn.commit()
        return cursor.lastrowid


def update_local_lead_sync(local_lead_id: int, sync_status: str, jaldee_lead_id: Optional[str], sync_error: Optional[str]):
    now = utc_now()
    with get_db_connection() as conn:
        conn.execute(
            """
            UPDATE leads
            SET sync_status = ?,
                jaldee_lead_id = ?,
                sync_error = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (sync_status, jaldee_lead_id, sync_error, now, local_lead_id),
        )
        conn.commit()


def is_lead_intent(text: str) -> bool:
    lower = (text or "").lower().strip()
    return any(phrase in lower for phrase in LEAD_TRIGGER_PHRASES)


def format_local_lead_id(row_id: int) -> str:
    return f"LD-{row_id:04d}"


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


def get_openai_reply(session_id: str, incoming: str) -> str:
    if not openai_client:
        lower = incoming.lower()
        if "karty" in lower:
            return FALLBACK_KNOWLEDGE["karty"]
        if "booking" in lower or "bookings" in lower:
            return FALLBACK_KNOWLEDGE["bookings"]
        if "price" in lower or "pricing" in lower:
            return FALLBACK_KNOWLEDGE["pricing"]
        return FALLBACK_KNOWLEDGE["jaldee"]

    recent = get_recent_messages(session_id, limit=6)

    conversation_input = [{"role": "system", "content": SYSTEM_PROMPT}]
    for row in recent:
        role = "assistant" if row["direction"] == "outbound" else "user"
        conversation_input.append({"role": role, "content": row["message_text"]})
    conversation_input.append({"role": "user", "content": incoming})

    response = openai_client.responses.create(
        model=OPENAI_MODEL,
        input=conversation_input
    )

    reply_text = (response.output_text or "").strip()
    if not reply_text:
        reply_text = "Sure — I can help with that. Could you tell me a little more about what you need?"
    return reply_text


# -----------------------------
# Jaldee token + lead integration
# -----------------------------
async def login_for_user_token() -> str:
    if not JALDEE_SP_TOKEN:
        raise Exception("Missing JALDEE_SP_TOKEN in .env")
    if not JALDEE_LOGIN_ID or not JALDEE_PASSWORD:
        raise Exception("Missing JALDEE_LOGIN_ID or JALDEE_PASSWORD in .env")

    url = f"{JALDEE_BASE_URL}/api/rest/provider/login"
    headers = {
        "Authorization": JALDEE_SP_TOKEN,
        "Content-Type": "application/json",
    }
    payload = {
        "loginId": JALDEE_LOGIN_ID,
        "password": JALDEE_PASSWORD,
    }

    async with httpx.AsyncClient(timeout=20.0) as client_http:
        resp = await client_http.post(url, json=payload, headers=headers)

    print("LOGIN STATUS:", resp.status_code)
    print("LOGIN BODY:", resp.text)

    if resp.status_code >= 400:
        raise Exception(f"Login failed: {resp.status_code} {resp.text}")

    try:
        data = resp.json()
    except Exception:
        raise Exception(f"Login response was not JSON. Status={resp.status_code}, Body={resp.text[:500]}")

    user_token = data.get("userToken")
    if not user_token:
        raise Exception(f"userToken missing in login response: {data}")

    return user_token


async def get_jaldee_user_token(force_refresh: bool = False) -> str:
    global _runtime_user_token, _runtime_token_source

    if not force_refresh and _runtime_user_token:
        return _runtime_user_token

    login_error = None

    try:
        fresh_token = await login_for_user_token()
        _runtime_user_token = fresh_token
        _runtime_token_source = "login"
        print("USING LOGIN USER TOKEN")
        return fresh_token
    except Exception as e:
        login_error = str(e)
        print("LOGIN TOKEN FETCH FAILED:", login_error)

    if JALDEE_USER_TOKEN:
        _runtime_user_token = JALDEE_USER_TOKEN
        _runtime_token_source = "env"
        print("FALLING BACK TO JALDEE_USER_TOKEN FROM ENV")
        return JALDEE_USER_TOKEN

    raise Exception(login_error or "Unable to get Jaldee user token")


async def create_jaldee_lead(
    first_name: str,
    phone: str,
    city: str,
) -> str:
    if not JALDEE_CHANNEL_ENC_UID:
        raise Exception("Missing JALDEE_CHANNEL_ENC_UID in .env")

    clean_phone = sanitize_phone(phone)

    payload = {
        "channelEncUid": JALDEE_CHANNEL_ENC_UID,
        "crmLeadConsumer": {
            "firstName": first_name,
            "lastName": "",
            "countryCode": "+91",
            "phone": clean_phone,
            "email": "web.demo@example.com",
        },
        "templateSchemaValue": {
            "country": "India",
            "city": city or "Not Provided",
            "workExperience": "0-5",
            "agreeTerms": True,
            "industry": "small_business_entrepreneur",
        },
    }

    async def _post_with_token(user_token: str):
        url = f"{JALDEE_BASE_URL}/api/rest/crm/lead"
        headers = {
            "Authorization": user_token,
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=20.0) as client_http:
            return await client_http.post(url, json=payload, headers=headers)

    user_token = await get_jaldee_user_token(force_refresh=False)
    resp = await _post_with_token(user_token)

    if resp.status_code == 419:
        print("LEAD CALL GOT 419. REFRESHING TOKEN AND RETRYING ONCE.")
        user_token = await get_jaldee_user_token(force_refresh=True)
        resp = await _post_with_token(user_token)

    print("LEAD STATUS:", resp.status_code)
    print("LEAD BODY:", resp.text)

    if resp.status_code == 419:
        raise Exception("Jaldee user token expired and refresh did not succeed.")

    if resp.status_code == 422:
        raise Exception(f"Invalid Jaldee user token or payload issue: {resp.text}")

    if resp.status_code >= 400:
        raise Exception(f"Lead create failed: {resp.status_code} {resp.text}")

    try:
        data = resp.json()
        if isinstance(data, str):
            return data
        return str(data)
    except Exception:
        return resp.text.strip().strip('"')


# -----------------------------
# Human-friendly minimal lead flow
# -----------------------------
def start_lead_flow(session_id: str):
    upsert_session(session_id=session_id, current_step="ask_first_name")


async def handle_lead_flow(session_id: str, incoming: str, row):
    text = (incoming or "").strip()
    lower = text.lower()
    step = row["current_step"]

    if lower == "cancel":
        clear_session(session_id)
        return "Okay — I’ve stopped that for now. You can ask me something else anytime."

    if step == "ask_first_name":
        if not text or lower == "skip":
            return "Sure — I’ll need your first name to continue."
        upsert_session(
            session_id=session_id,
            current_step="ask_phone",
            first_name=text,
            phone=row["phone"],
            city=row["city"],
        )
        return "Thanks. What’s the best phone number for our team to reach you?"

    if step == "ask_phone":
        if not is_valid_phone(text):
            return "That number doesn’t look right yet. Could you send it once more? Example: 9745XXXXXX"
        upsert_session(
            session_id=session_id,
            current_step="ask_city",
            first_name=row["first_name"],
            phone=normalize_phone(text),
            city=row["city"],
        )
        return "Got it. Which city are you from? You can reply 'skip' if you'd like."

    if step == "ask_city":
        city = "" if lower == "skip" else text

        local_lead_id = create_local_lead(
            session_id=session_id,
            first_name=row["first_name"],
            phone=row["phone"],
            city=city,
        )

        try:
            jaldee_lead_id = await create_jaldee_lead(
                first_name=row["first_name"],
                phone=row["phone"],
                city=city,
            )

            update_local_lead_sync(
                local_lead_id=local_lead_id,
                sync_status="synced",
                jaldee_lead_id=jaldee_lead_id,
                sync_error=None,
            )

            clear_session(session_id)

            return (
                f"Perfect — I’ve created your request successfully.\n\n"
                f"Local Lead ID: {format_local_lead_id(local_lead_id)}\n"
                f"Jaldee Lead ID: {jaldee_lead_id}\n\n"
                "Our team will get in touch with you shortly."
            )

        except Exception as e:
            update_local_lead_sync(
                local_lead_id=local_lead_id,
                sync_status="failed",
                jaldee_lead_id=None,
                sync_error=str(e),
            )
            clear_session(session_id)

            return (
                f"I’ve saved your request locally as {format_local_lead_id(local_lead_id)}, "
                "but I couldn’t sync it to Jaldee just now.\n\n"
                f"Reason: {str(e)}"
            )

    clear_session(session_id)
    return "Something went wrong in the form flow. Please type 'schedule demo' to start again."


async def process_chat_message(session_id: str, incoming: str) -> str:
    active_session = get_session(session_id)

    if active_session:
        return await handle_lead_flow(session_id, incoming, active_session)

    if is_lead_intent(incoming):
        start_lead_flow(session_id)
        return "Sure — I’d be happy to help with that. First, may I know your first name?"

    return get_openai_reply(session_id, incoming)


# -----------------------------
# Routes
# -----------------------------
@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/env-check")
def env_check():
    return {
        "base_url": JALDEE_BASE_URL,
        "has_sp_token": bool(JALDEE_SP_TOKEN),
        "has_user_token": bool(JALDEE_USER_TOKEN),
        "has_login_id": bool(JALDEE_LOGIN_ID),
        "has_password": bool(JALDEE_PASSWORD),
        "channel_enc_uid": JALDEE_CHANNEL_ENC_UID,
    }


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
            SELECT session_id, current_step, first_name, phone, city, updated_at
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
            SELECT id, session_id, first_name, phone, city,
                   status, jaldee_lead_id, sync_status, sync_error, created_at, updated_at
            FROM leads
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/test-jaldee-lead")
async def test_jaldee_lead():
    try:
        lead_id = await create_jaldee_lead(
            first_name="Krishna",
            phone="+919745355216",
            city="Thrissur",
        )
        return {"ok": True, "jaldee_lead_id": lead_id}
    except Exception as e:
        return {"ok": False, "error": str(e)}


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
        reply_text = "Something went wrong on my side. Please try again in a moment."

    save_message(session_id, "outbound", reply_text)
    return {"reply": reply_text}


@app.post("/whatsapp")
async def whatsapp_webhook(
    Body: str = Form(default=""),
    From: str = Form(default="")
):
    incoming = (Body or "").strip()
    session_id = (From or "whatsapp-user").strip()

    twiml = MessagingResponse()

    if not incoming:
        twiml.message("Hi! I’m the Jaldee assistant. Ask about products, pricing, or type 'schedule demo' to get started.")
        return Response(content=str(twiml), media_type="text/xml")

    save_message(session_id, "inbound", incoming)

    try:
        reply_text = await process_chat_message(session_id, incoming)
    except Exception as e:
        print("WHATSAPP ERROR:", str(e))
        reply_text = "Something went wrong on my side. Please try again in a moment."

    save_message(session_id, "outbound", reply_text)

    twiml.message(reply_text)
    return Response(content=str(twiml), media_type="text/xml")


@app.get("/web", response_class=HTMLResponse)
def web_chat():
    return """
<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8" />
  <title>Jaldee Lead Chat</title>
  <style>
    body {
      margin: 0;
      font-family: Arial, sans-serif;
      background: #0f172a;
      color: white;
    }
    .wrapper {
      max-width: 900px;
      margin: 0 auto;
      padding: 24px;
    }
    .title {
      font-size: 28px;
      font-weight: bold;
      margin-bottom: 8px;
    }
    .subtitle {
      color: #cbd5e1;
      margin-bottom: 18px;
    }
    .chat-box {
      background: #111827;
      border: 1px solid #334155;
      border-radius: 16px;
      padding: 16px;
      height: 520px;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }
    .msg {
      max-width: 75%;
      padding: 12px 14px;
      border-radius: 14px;
      white-space: pre-wrap;
      line-height: 1.45;
    }
    .user {
      align-self: flex-end;
      background: #2563eb;
    }
    .bot {
      align-self: flex-start;
      background: #1e293b;
      border: 1px solid #475569;
    }
    .input-row {
      display: flex;
      gap: 12px;
      margin-top: 16px;
    }
    input {
      flex: 1;
      padding: 14px;
      border-radius: 12px;
      border: 1px solid #475569;
      background: #0b1220;
      color: white;
      font-size: 16px;
    }
    button {
      padding: 14px 18px;
      border: none;
      border-radius: 12px;
      background: #22c55e;
      color: #04130a;
      font-weight: bold;
      cursor: pointer;
    }
    .quick {
      display: flex;
      gap: 10px;
      flex-wrap: wrap;
      margin-top: 14px;
      margin-bottom: 14px;
    }
    .quick button {
      background: #1e293b;
      color: #fff;
      border: 1px solid #475569;
      font-weight: normal;
    }
  </style>
</head>
<body>
  <div class="wrapper">
    <div class="title">Jaldee Lead Chat</div>
    <div class="subtitle">Ask about products or start a demo request.</div>

    <div class="quick">
      <button onclick="sendQuick('What is Jaldee?')">What is Jaldee?</button>
      <button onclick="sendQuick('What is Karty?')">What is Karty?</button>
      <button onclick="sendQuick('Pricing')">Pricing</button>
      <button onclick="sendQuick('Schedule demo')">Schedule demo</button>
      <button onclick="sendQuick('Cancel')">Cancel flow</button>
    </div>

    <div id="chatBox" class="chat-box"></div>

    <form id="chatForm" class="input-row">
      <input id="messageInput" type="text" placeholder="Type your message..." autocomplete="off" />
      <button type="submit">Send</button>
    </form>
  </div>

  <script>
    const chatBox = document.getElementById("chatBox");
    const form = document.getElementById("chatForm");
    const input = document.getElementById("messageInput");

    function addMessage(text, role) {
      const div = document.createElement("div");
      div.className = "msg " + role;
      div.textContent = text;
      chatBox.appendChild(div);
      chatBox.scrollTop = chatBox.scrollHeight;
    }

    async function sendMessage(message) {
      if (!message || !message.trim()) return;

      addMessage(message, "user");

      const response = await fetch("/chat-web", {
        method: "POST",
        headers: {
          "Content-Type": "application/json"
        },
        body: JSON.stringify({
          message: message,
          session_id: "web-user"
        })
      });

      const data = await response.json();
      addMessage(data.reply || "No reply received.", "bot");
    }

    function sendQuick(text) {
      sendMessage(text);
    }

    form.addEventListener("submit", async function (e) {
      e.preventDefault();
      const msg = input.value;
      input.value = "";
      await sendMessage(msg);
    });

    addMessage(
      "Hi! I’m the Jaldee assistant. Ask about products, pricing, or type 'schedule demo' whenever you're ready.",
      "bot"
    );
  </script>
</body>
</html>
"""