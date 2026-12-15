import re
from datetime import datetime
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.models import Appointment, Doctor
from app.slots import check_slot
from app.clinic import format_full, format_short


def appt_to_dict(a: Appointment) -> dict:
    return {
        "id": a.id,
        "patient": a.patient.name,
        "doctor": a.doctor.name,
        "doctor_id": a.doctor_id,
        "speciality": a.doctor.speciality,
        "start": a.start_at.isoformat(),
        "date": a.start_at.strftime("%a %d %b %Y").replace(" 0", " "),
        "time": a.start_at.strftime("%H:%M"),
        "full": format_full(a.start_at),
        "short": format_short(a.start_at),
        "status": a.status,
        "reason": a.reason,
    }


def get_my_appointments(db, patient_id: int) -> list[dict]:
    rows = db.scalars(select(Appointment).where(Appointment.patient_id == patient_id)
                      .order_by(Appointment.status, Appointment.start_at))
    return [appt_to_dict(a) for a in rows]


def get_my_appointment(db, patient_id: int, appt_id: int) -> Appointment | None:
    a = db.get(Appointment, appt_id)
    return a if a and a.patient_id == patient_id else None


def find_doctor(db, text: str) -> Doctor | None:
    """Match free text against each doctor's name and keywords stored in the database."""
    if not text:
        return None
    t = text.lower()
    for d in db.scalars(select(Doctor).order_by(Doctor.id)):
        words = [w.strip().lower() for w in (d.keywords or "").split(",") if w.strip()]
        words.append(d.name.lower().replace("dr. ", "").split()[0])
        if any(re.search(rf"\b{re.escape(w)}", t) for w in words):
            return d
    return None


def list_doctors(db) -> list[dict]:
    from app.slots import working_days
    out = []
    for d in db.scalars(select(Doctor).order_by(Doctor.id)):
        s = d.schedules[0] if d.schedules else None
        out.append({"id": d.id, "name": d.name, "speciality": d.speciality,
                    "days": working_days(db, d.id),
                    "hours": f"{s.start_time:%H:%M}-{s.end_time:%H:%M}" if s else ""})
    return out


def _commit_or_taken(db) -> dict | None:
    try:
        db.commit()
        return None
    except IntegrityError:          # unique index fired: someone took the slot a moment ago
        db.rollback()
        return {"ok": False, "reason": "SLOT_TAKEN"}


def book(db, patient_id: int, doctor_id: int, start: datetime, reason: str | None = None) -> dict:
    chk = check_slot(db, doctor_id, start)
    if not chk["ok"]:
        return chk
    a = Appointment(patient_id=patient_id, doctor_id=doctor_id, start_at=start, status="BOOKED", reason=reason)
    db.add(a)
    err = _commit_or_taken(db)
    if err:
        return err
    db.refresh(a)
    return {"ok": True, "appointment": appt_to_dict(a)}


def reschedule(db, patient_id: int, appt_id: int, new_start: datetime, new_doctor_id: int | None = None) -> dict:
    a = get_my_appointment(db, patient_id, appt_id)
    if not a or a.status != "BOOKED":
        return {"ok": False, "reason": "NOT_FOUND"}
    doctor_id = new_doctor_id or a.doctor_id
    chk = check_slot(db, doctor_id, new_start, ignore_appt_id=a.id)
    if not chk["ok"]:
        return chk
    old = a.start_at
    a.start_at, a.doctor_id = new_start, doctor_id
    err = _commit_or_taken(db)
    if err:
        return err
    db.refresh(a)
    return {"ok": True, "appointment": appt_to_dict(a), "old_start": old.isoformat()}


def cancel(db, patient_id: int, appt_id: int) -> dict:
    a = get_my_appointment(db, patient_id, appt_id)
    if not a or a.status != "BOOKED":
        return {"ok": False, "reason": "NOT_FOUND"}
    a.status = "CANCELLED"
    db.commit()
    db.refresh(a)
    return {"ok": True, "appointment": appt_to_dict(a)}
