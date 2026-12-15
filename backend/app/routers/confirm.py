"""POST /api/confirm: the ONLY place appointments change.

Runs a PENDING action that the AI proposed, for the session user only.

Flow (safe even though Person A's book/reschedule/cancel commit inside):
  1. claim:  UPDATE pending SET status=CONFIRMED WHERE id, patient, status=PENDING  -> commit
             (a double click or a second tab gets rowcount 0 -> "no longer active")
  2. call:   book / reschedule / cancel with user.id from the session
  3. failure -> set the claimed row to REJECTED and commit
"""
from __future__ import annotations

import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.ai.deps import (
    PendingAction, book, cancel, format_full, get_db, get_my_appointments, nearest_free_slots,
    require_patient, reschedule,
)

log = logging.getLogger(__name__)
router = APIRouter()

NOT_ACTIVE = "This request is no longer active."
FAILED = "Something went wrong. Nothing was changed."
REASON_TEXT = {
    "PAST": "That time has already passed. Nothing was changed.",
    "NOT_FOUND": "That appointment no longer exists. Nothing was changed.",
    "CLINIC_CLOSED": "The clinic is closed on that day. Nothing was changed.",
    "DOCTOR_OFF": "The doctor doesn't work on that day. Nothing was changed.",
    "OUTSIDE_HOURS": "That time is outside the doctor's hours. Nothing was changed.",
    "NOT_ON_SLOT": "Appointments start on the hour or half hour. Nothing was changed.",
}
UNKNOWN_REASON = "Sorry, that change couldn't be made. Nothing was changed."


class ConfirmIn(BaseModel):
    pending_id: int
    decision: str


def _claim(db, user, pending_id: int, new_status: str) -> PendingAction | None:
    """Atomically move this user's PENDING row to new_status. None if missing/foreign/already handled."""
    n = db.query(PendingAction).filter(
        PendingAction.id == pending_id, PendingAction.patient_id == user.id,
        PendingAction.status == "PENDING",
    ).update({"status": new_status}, synchronize_session=False)
    db.commit()
    return db.get(PendingAction, pending_id) if n == 1 else None


def _set_status(db, pending_id: int, status: str) -> None:
    db.query(PendingAction).filter(PendingAction.id == pending_id).update(
        {"status": status}, synchronize_session=False)
    db.commit()


def _start(value) -> datetime | None:
    if value is None or isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def _run(db, user, pending_id: int, decision: str) -> dict:
    if decision == "cancel":
        if _claim(db, user, pending_id, "REJECTED") is None:
            return {"ok": False, "message": NOT_ACTIVE}
        return {"ok": True, "message": "Okay, nothing was changed."}

    p = _claim(db, user, pending_id, "CONFIRMED")
    if p is None:
        return {"ok": False, "message": NOT_ACTIVE}
    action, appt_id, doctor_id, new_start = p.action, p.appointment_id, p.doctor_id, _start(p.new_start)

    try:
        old_start = None
        if action in ("RESCHEDULE", "CANCEL"):
            appt = next((a for a in get_my_appointments(db, user.id) if a["id"] == appt_id), None)
            old_start = _start(appt["start"]) if appt else None

        # user.id always from the session, never from the pending row or the AI
        if action == "BOOK":
            r = book(db, user.id, doctor_id, new_start)
        elif action == "RESCHEDULE":
            r = reschedule(db, user.id, appt_id, new_start)
        elif action == "CANCEL":
            r = cancel(db, user.id, appt_id)
        else:
            r = {"ok": False, "reason": "UNKNOWN_ACTION"}
    except Exception:  # noqa: BLE001 - Person A's code failed: undo, close the request
        log.exception("confirm %s failed for patient %s", pending_id, user.id)
        db.rollback()
        try:
            _set_status(db, pending_id, "REJECTED")
        except Exception:  # noqa: BLE001
            log.exception("could not reject pending %s", pending_id)
        return {"ok": False, "message": FAILED}

    if r.get("ok"):
        doctor = r.get("appointment", {}).get("doctor", "your doctor")
        if action == "BOOK":
            msg = f"Done. Your appointment with {doctor} is booked for {format_full(new_start)}."
        elif action == "RESCHEDULE":
            msg = f"Done. Your appointment with {doctor} is now on {format_full(new_start)}."
        else:
            when = f" on {format_full(old_start)}" if old_start else ""
            msg = f"Done. Your appointment with {doctor}{when} is cancelled."
        return {"ok": True, "message": msg}

    _set_status(db, pending_id, "REJECTED")
    reason = r.get("reason")
    if reason == "SLOT_TAKEN":
        alts = nearest_free_slots(db, doctor_id, new_start, 3) if new_start else []
        return {"ok": False, "message": "Sorry, this slot was just taken.",
                "alternatives": [format_full(x) for x in sorted(alts)]}
    return {"ok": False, "message": REASON_TEXT.get(reason, UNKNOWN_REASON)}


def do_confirm(db, user, pending_id: int, decision: str) -> dict:
    """decision: 'confirm' | 'cancel'. Saves exactly one assistant chat message with the outcome."""
    from app.routers.chat import save_message   # lazy: chat.py imports this module lazily too
    result = _run(db, user, pending_id, decision)
    text = result["message"]
    if result.get("alternatives"):
        text += "\n" + "\n".join(f"- {a}" for a in result["alternatives"])
    try:
        save_message(db, user.id, "assistant", text)
    except Exception:  # noqa: BLE001 - the outcome stands even if the chat log fails
        log.exception("could not save confirm outcome for patient %s", user.id)
        db.rollback()
    return result


@router.post("/api/confirm")
def confirm(body: ConfirmIn, user=Depends(require_patient), db=Depends(get_db)):
    if body.decision not in ("confirm", "cancel"):
        raise HTTPException(status_code=400, detail="decision must be 'confirm' or 'cancel'")
    return do_confirm(db, user, body.pending_id, body.decision)
