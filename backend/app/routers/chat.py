"""POST /api/chat: patient talks to the booking assistant.

The AI only proposes changes (via propose_change -> PENDING row + card).
Only /api/confirm (do_confirm) changes appointments.
The patient is always the session user; nothing from the message or the AI picks the patient.
"""
from __future__ import annotations

import json
import logging
import re
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.ai.deps import ChatMessage, PendingAction, get_db, require_patient
from app.ai.llm import AIDown, call_llm
from app.ai.prompt import build_system_prompt
from app.ai.tools import TOOLS, run_tool, step_text

log = logging.getLogger(__name__)
router = APIRouter()

MAX_LEN = 500
HISTORY = 15          # messages sent to the AI
HISTORY_PAGE = 50     # messages shown on page load
MAX_ROUNDS = 5
CARD_MARKER = "\n[[CARD]]"   # stored assistant content = text + CARD_MARKER + card JSON

EMERGENCY_WORDS = [
    "chest pain", "can't breathe", "cant breathe", "cannot breathe", "breathing problem",
    "unconscious", "heavy bleeding", "stroke", "seene mein dard", "seene me dard", "saans nahi", "behosh",
]
EMERGENCY_REPLY = ("This may be an emergency. Please call 1122 or go to the nearest "
                   "emergency department now.")
YES = {"yes", "y", "haan", "han", "ha", "ji", "ji haan", "ok", "okay", "confirm",
       "theek hai", "thik hai", "sure"}
NO = {"no", "n", "nahi", "nahin", "cancel", "leave it", "no leave it", "rehne do", "mat karo"}

UNAVAILABLE = {"error": "The assistant is unavailable right now. Please try again in a moment."}
NO_ANSWER_REPLY = "Sorry, I couldn't finish that request. Please try again with a little more detail."


class ChatIn(BaseModel):
    message: str = ""


# ---------------------------------------------------------------- storage
def save_message(db, patient_id: int, role: str, content: str) -> int:
    row = ChatMessage(patient_id=patient_id, role=role, content=content)
    db.add(row)
    db.commit()
    return row.id


def delete_message(db, message_id: int) -> None:
    db.query(ChatMessage).filter(ChatMessage.id == message_id).delete(synchronize_session=False)
    db.commit()


def recent_messages(db, patient_id: int, n: int = HISTORY) -> list[tuple[str, str]]:
    """Last n (role, content) of this patient, oldest first."""
    rows = (db.query(ChatMessage).filter(ChatMessage.patient_id == patient_id)
            .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc()).limit(n).all())
    return [(r.role, r.content) for r in reversed(rows)]


def get_open_pending(db, patient_id: int) -> PendingAction | None:
    """This patient's newest PENDING action, or None."""
    return (db.query(PendingAction)
            .filter(PendingAction.patient_id == patient_id, PendingAction.status == "PENDING")
            .order_by(PendingAction.id.desc()).first())


def _pending_status(db, pending_id) -> str:
    row = db.get(PendingAction, pending_id) if pending_id else None
    return row.status if row else "UNKNOWN"


def reject_pending(db, pending_id) -> None:
    """Mark one PENDING action REJECTED (no-op if it is no longer PENDING)."""
    db.query(PendingAction).filter(
        PendingAction.id == pending_id, PendingAction.status == "PENDING"
    ).update({"status": "REJECTED"}, synchronize_session=False)
    db.commit()


def with_card(text: str, card: dict | None) -> str:
    return text + CARD_MARKER + json.dumps(card) if card else text


def split_card(content: str) -> tuple[str, dict | None]:
    if CARD_MARKER not in content:
        return content, None
    text, raw = content.split(CARD_MARKER, 1)
    try:
        return text, json.loads(raw)
    except json.JSONDecodeError:
        return text, None


# ---------------------------------------------------------------- helpers
def _normalize(text: str) -> str:
    text = text.lower().replace("’", "'")
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def _is_emergency(text: str) -> bool:
    t = text.lower().replace("’", "'")
    return any(w in t for w in EMERGENCY_WORDS)


def _history_for_llm(db, patient_id: int) -> list[dict]:
    out = []
    for role, content in recent_messages(db, patient_id):
        if role == "assistant":
            text, card = split_card(content)
            if card:
                status = _pending_status(db, card.get("pending_id"))
                text = f"{text}\n[A confirmation card was shown: {card.get('question')}, status {status}]".strip()
            content = text
        out.append({"role": role, "content": content})
    return out


def _assistant_with_tools(msg) -> dict:
    return {
        "role": "assistant",
        "content": msg.content,
        "tool_calls": [
            {"id": tc.id, "type": "function",
             "function": {"name": tc.function.name, "arguments": tc.function.arguments or "{}"}}
            for tc in msg.tool_calls
        ],
    }


# ---------------------------------------------------------------- endpoint
@router.post("/api/chat")
def chat(body: ChatIn, user=Depends(require_patient), db=Depends(get_db)):
    text = (body.message or "").strip()
    if not text or len(text) > MAX_LEN:
        return {"error": "Please type a shorter message."}

    # 1. Emergency: fixed reply, no AI, nothing pending or booked.
    if _is_emergency(text):
        save_message(db, user.id, "user", text)
        save_message(db, user.id, "assistant", EMERGENCY_REPLY)
        return {"reply": EMERGENCY_REPLY, "steps": [], "card": None}

    # 2. Plain yes/no while a confirmation is open: same path as the Confirm/Cancel buttons.
    pending = get_open_pending(db, user.id)
    word = _normalize(text)
    if pending is not None and (word in YES or word in NO):
        from app.routers.confirm import do_confirm   # lazy: confirm may import helpers from this module
        save_message(db, user.id, "user", text)
        result = do_confirm(db, user, pending.id, "confirm" if word in YES else "cancel")
        reply = result.get("message", "")
        if result.get("alternatives"):
            reply += "\n" + "\n".join(f"- {a}" for a in result["alternatives"])
        return {"reply": reply, "steps": [], "card": None, "ok": result.get("ok", False)}

    # 3. Normal AI turn.
    user_msg_id = save_message(db, user.id, "user", text)
    messages = [{"role": "system", "content": build_system_prompt(db)}] + _history_for_llm(db, user.id)
    steps: list[str] = []
    created: list[int] = []      # pending ids proposed in this turn
    card = None
    reply = None
    try:
        for _ in range(MAX_ROUNDS):
            msg = call_llm(messages, TOOLS).choices[0].message
            if not msg.tool_calls:
                reply = msg.content
                break
            messages.append(_assistant_with_tools(msg))
            for tc in msg.tool_calls:
                name = tc.function.name
                try:
                    args = json.loads(tc.function.arguments or "{}")
                    if not isinstance(args, dict):
                        raise ValueError
                except (json.JSONDecodeError, ValueError):
                    result, new_card = {"ok": False, "error": "bad arguments"}, None
                else:
                    steps.append(step_text(name, args, db))
                    result, new_card = run_tool(name, args, db, user)   # session user only
                if new_card:
                    card = new_card
                    created.append(new_card["pending_id"])
                messages.append({"role": "tool", "tool_call_id": tc.id,
                                 "content": json.dumps(result, default=str)})

        if not reply:
            reply = card["question"] if card else NO_ANSWER_REPLY
        # The card must match the newest PENDING row; an older card in this turn may have been superseded.
        if card and _pending_status(db, card["pending_id"]) != "PENDING":
            card = None
        save_message(db, user.id, "assistant", with_card(reply, card))
    except Exception as e:  # noqa: BLE001 - AIDown or any bug: no half-finished turn, no open card-less proposal
        if isinstance(e, AIDown):
            log.warning("AI down for patient %s", user.id)
        else:
            log.exception("chat turn failed for patient %s", user.id)
        try:
            db.rollback()
            for pid in created:
                reject_pending(db, pid)
            delete_message(db, user_msg_id)     # "Try again" resends it; don't keep it twice
        except Exception:  # noqa: BLE001
            log.exception("could not clean up failed turn for patient %s", user.id)
        return dict(UNAVAILABLE)

    return {"reply": reply, "steps": steps, "card": card}


@router.get("/api/chat/history")
def chat_history(user=Depends(require_patient), db=Depends(get_db)):
    """This patient's recent chat, oldest first: [{role, content, card, card_status}]."""
    out = []
    for role, content in recent_messages(db, user.id, HISTORY_PAGE):
        text, card = split_card(content) if role == "assistant" else (content, None)
        out.append({"role": role, "content": text, "card": card,
                    "card_status": _pending_status(db, card.get("pending_id")) if card else None})
    return out
