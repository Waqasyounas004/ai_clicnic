"""Tools the LLM can call. The patient is always the session `user`; no tool takes a patient_id.

Nothing here changes an appointment. propose_change only stores a PENDING action;
POST /api/confirm is the only place that books, moves or cancels.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, time

from app.ai.deps import (
    PendingAction, check_slot, find_doctor, format_full, format_short, get_free_slots,
    get_my_appointments, list_doctors, nearest_free_slots, parse_time, resolve_date,
)

log = logging.getLogger(__name__)

# ---------------------------------------------------------------- schemas
TOOLS = [
    {"type": "function", "function": {
        "name": "list_doctors",
        "description": "List the clinic's doctors with speciality, working days and hours.",
        "parameters": {"type": "object", "properties": {}},
    }},
    {"type": "function", "function": {
        "name": "get_my_appointments",
        "description": "List the logged-in patient's own upcoming appointments (with ids).",
        "parameters": {"type": "object", "properties": {}},
    }},
    {"type": "function", "function": {
        "name": "get_available_slots",
        "description": "Free 30-minute slots for one doctor on one date. Use before offering any time.",
        "parameters": {"type": "object", "properties": {
            "doctor": {"type": "string", "description": "Doctor name or speciality, e.g. 'Nadia' or 'dentist'"},
            "date": {"type": "string", "description": "YYYY-MM-DD (preferred) or a word like 'friday', 'kal'"},
        }, "required": ["doctor", "date"]},
    }},
    {"type": "function", "function": {
        "name": "propose_change",
        "description": ("Propose booking, rescheduling or cancelling. Shows the patient a confirmation card; "
                        "nothing changes until they press Confirm."),
        "parameters": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["BOOK", "RESCHEDULE", "CANCEL"]},
            "appointment_id": {"type": "integer",
                               "description": "Existing appointment id (RESCHEDULE/CANCEL), from get_my_appointments"},
            "doctor": {"type": "string", "description": "Doctor name or speciality (BOOK)"},
            "date": {"type": "string", "description": "New date, YYYY-MM-DD (BOOK/RESCHEDULE)"},
            "time": {"type": "string", "description": "New time HH:MM 24h, or 'same time' (BOOK/RESCHEDULE)"},
        }, "required": ["action"]},
    }},
]

_REASONS = {
    "CLINIC_CLOSED": "The clinic is closed on Saturdays and Sundays.",
    "DOCTOR_OFF": "The doctor does not work on that day.",
    "OUTSIDE_HOURS": "That time is outside the doctor's working hours.",
    "NOT_ON_SLOT": "Appointments start on the hour or half hour (:00 or :30).",
    "PAST": "That time has already passed.",
    "SLOT_TAKEN": "That slot is already booked.",
    "NOT_FOUND": "That appointment was not found among your appointments.",
}


class ToolError(Exception):
    """Bad or missing argument; message goes back to the LLM."""


# ---------------------------------------------------------------- helpers
def _resolve(word) -> date:
    """Person A's resolve_date (weekday names already never mean today)."""
    if not word:
        raise ToolError("Please give a date.")
    w = re.sub(r"^(next|this|coming)\s+", "", str(word).strip().lower())
    try:
        d = resolve_date(w)
    except ValueError:          # e.g. "2026-02-30"
        d = None
    if d is None:
        raise ToolError(f"I couldn't understand the date '{word}'.")
    return d


def _parse_time(text) -> time | None:
    """Person A's parse_time ('11', '4pm', '16:00'; bare 1-7 = afternoon). 'same time'/empty -> None."""
    if not text or "same" in str(text).lower():
        return None
    hm = parse_time(text)
    if hm is None:
        raise ToolError(f"I couldn't understand the time '{text}'. Use HH:MM.")
    return time(*hm)


def _doctor(db, text):
    doc = find_doctor(db, text or "")
    if doc is None:
        raise ToolError(f"No doctor matches '{text}'. Doctors: "
                        + ", ".join(d["name"] for d in list_doctors(db)))
    return doc


def _first_name(full: str) -> str:
    parts = full.replace("Dr.", "").split()
    return parts[0] if parts else full


def _start_of(appt: dict) -> datetime:
    s = appt["start"]
    return s if isinstance(s, datetime) else datetime.fromisoformat(str(s))


def _booked(db, user) -> list[dict]:
    """The patient's BOOKED appointments, only the fields the AI needs."""
    return [{"id": a["id"], "doctor": a["doctor"], "doctor_id": a["doctor_id"],
             "speciality": a.get("speciality"), "start": a["start"],
             "when": a.get("full") or format_full(_start_of(a)), "status": a["status"]}
            for a in get_my_appointments(db, user.id) if a.get("status") == "BOOKED"]


def _fail(reason: str, **extra) -> dict:
    return {"ok": False, "reason": reason, "explanation": _REASONS.get(reason, reason), **extra}


# ---------------------------------------------------------------- step text (UI progress line)
def step_text(name: str, args: dict, db) -> str:
    if name == "list_doctors":
        return "Looking up our doctors…"
    if name == "get_my_appointments":
        return "Fetching your appointments…"
    if name == "get_available_slots":
        try:
            doc = _doctor(db, args.get("doctor"))
            d = _resolve(args.get("date"))
            return f"Checking Dr. {_first_name(doc.name)}'s availability on {d:%A} {d.day} {d:%B}…"
        except Exception:  # noqa: BLE001 - progress text must never fail
            return "Checking availability…"
    if name == "propose_change":
        return "Preparing your confirmation…"
    return "Working…"


# ---------------------------------------------------------------- handlers
def _list_doctors(args, db, user):
    return {"ok": True, "doctors": list_doctors(db)}, None


def _get_my_appointments(args, db, user):
    appts = _booked(db, user)
    return {"ok": True, "appointments": appts, "count": len(appts)}, None


def _get_available_slots(args, db, user):
    doc = _doctor(db, args.get("doctor"))
    day = _resolve(args.get("date"))
    res = get_free_slots(db, doc.id, day)
    out = {"doctor": doc.name, "date": f"{day:%A} {day.day} {day:%B %Y}", "date_iso": day.isoformat()}
    if res["ok"]:
        return {**out, "ok": True, "slots": res["slots"],
                "note": "No free slots that day." if not res["slots"] else ""}, None
    alts = nearest_free_slots(db, doc.id, datetime.combine(day, time(9)))
    return {**out, **_fail(res["reason"], working_days=res.get("working_days"),
                           alternatives=[format_full(x) for x in sorted(alts)])}, None


def _pick_appointment(args, db, user) -> dict:
    appts = _booked(db, user)
    aid = args.get("appointment_id")
    if aid in (None, ""):
        if len(appts) == 1:
            return appts[0]
        if not appts:
            raise ToolError("You have no upcoming appointments.")
        raise ToolError("You have several appointments; ask the patient which one: " + "; ".join(
            f"id {a['id']}: {a['doctor']} on {a['when']}" for a in appts))
    appt = next((a for a in appts if int(a["id"]) == int(aid)), None)
    if appt is None:
        raise ToolError(_REASONS["NOT_FOUND"])
    return appt


def _save_pending(db, user, action, appt_id, doctor_id, new_start) -> int:
    db.query(PendingAction).filter(
        PendingAction.patient_id == user.id, PendingAction.status == "PENDING"
    ).update({"status": "REJECTED"}, synchronize_session=False)
    row = PendingAction(patient_id=user.id, action=action, appointment_id=appt_id,
                        doctor_id=doctor_id, new_start=new_start, status="PENDING")
    db.add(row)
    db.commit()
    db.refresh(row)
    return row.id


def _propose_change(args, db, user):
    action = str(args.get("action", "")).upper()
    if action not in ("BOOK", "RESCHEDULE", "CANCEL"):
        raise ToolError("action must be BOOK, RESCHEDULE or CANCEL.")

    appt = old_start = None
    if action in ("RESCHEDULE", "CANCEL"):
        appt = _pick_appointment(args, db, user)
        old_start = _start_of(appt)

    if action == "CANCEL":
        doctor_name, doctor_id, new_start = appt.get("doctor"), appt.get("doctor_id"), None
    else:
        if action == "BOOK":
            doc = _doctor(db, args.get("doctor"))
            day = _resolve(args.get("date"))
            t = _parse_time(args.get("time"))
            if t is None:
                raise ToolError("Please give a time for the booking.")
            doctor_name, doctor_id = doc.name, doc.id
        else:  # RESCHEDULE keeps the doctor; missing date/time = keep the old one
            doctor_name, doctor_id = appt.get("doctor"), appt["doctor_id"]
            if args.get("doctor"):
                other = find_doctor(db, args["doctor"])
                if other is not None and other.id != doctor_id:
                    raise ToolError("Rescheduling keeps the same doctor. To see a different doctor, "
                                    "cancel this appointment and book a new one.")
            day = _resolve(args["date"]) if args.get("date") else old_start.date()
            t = _parse_time(args.get("time")) or old_start.time()
        new_start = datetime.combine(day, t)
        if appt is not None and new_start == old_start:
            raise ToolError("That is the same date and time as the current appointment.")
        chk = check_slot(db, doctor_id, new_start, ignore_appt_id=appt["id"] if appt else None)
        if not chk["ok"]:
            alts = nearest_free_slots(db, doctor_id, new_start)
            extra = {k: v for k, v in chk.items() if k not in ("ok", "reason")}   # e.g. hours, working_days
            return _fail(chk["reason"], requested=format_full(new_start),
                         alternatives=[format_full(x) for x in sorted(alts)], **extra), None

    pid = _save_pending(db, user, action, appt["id"] if appt else None, doctor_id, new_start)
    if action == "BOOK":
        q = f"Book an appointment with {doctor_name} on {format_short(new_start)}?"
    elif action == "RESCHEDULE":
        q = f"Move your appointment from {format_short(old_start)} to {format_short(new_start)}?"
    else:
        q = f"Cancel your appointment with {doctor_name} on {format_short(old_start)}?"
    card = {
        "pending_id": pid, "action": action, "doctor": doctor_name,
        "old": format_full(old_start) if old_start else None,
        "new": format_full(new_start) if new_start else None,
        "question": q,
    }
    result = {"ok": True, "pending": True, **{k: card[k] for k in ("action", "doctor", "old", "new")},
              "message": "A confirmation card is shown to the patient. Nothing has changed yet; "
                         "tell them to press Confirm."}
    return result, card


_HANDLERS = {
    "list_doctors": _list_doctors,
    "get_my_appointments": _get_my_appointments,
    "get_available_slots": _get_available_slots,
    "propose_change": _propose_change,
}


def run_tool(name: str, args, db, user) -> tuple[dict, dict | None]:
    """Run one tool call for the session user. Returns (result for the LLM, confirmation card or None)."""
    try:
        if isinstance(args, str):
            try:
                args = json.loads(args or "{}")
            except json.JSONDecodeError:
                raise ToolError("Tool arguments were not valid JSON.") from None
        args = args or {}
        args.pop("patient_id", None)  # never trust a patient id from the model
        handler = _HANDLERS.get(name)
        if handler is None:
            return {"ok": False, "error": f"Unknown tool '{name}'."}, None
        return handler(args, db, user)
    except ToolError as e:
        return {"ok": False, "error": str(e)}, None
    except Exception as e:  # noqa: BLE001 - a bad argument must not crash the chat
        log.exception("tool %s failed with args %r", name, args)
        db.rollback()
        return {"ok": False, "error": f"Could not run {name}: {type(e).__name__}."}, None
