from datetime import date, datetime, timedelta
from sqlalchemy import select
from app.config import CLINIC_NOW, CLINIC_TODAY
from app.models import Doctor, DoctorSchedule, Appointment
from app.clinic import DAY_NAMES

SLOT_MINUTES = 30


def _schedule(db, doctor_id: int, day: date) -> DoctorSchedule | None:
    return db.scalar(select(DoctorSchedule).where(
        DoctorSchedule.doctor_id == doctor_id, DoctorSchedule.weekday == day.weekday()))


def working_days(db, doctor_id: int) -> list[str]:
    rows = db.scalars(select(DoctorSchedule).where(DoctorSchedule.doctor_id == doctor_id)
                      .order_by(DoctorSchedule.weekday))
    return [DAY_NAMES[r.weekday] for r in rows]


def _all_slots(sched: DoctorSchedule, day: date) -> list[datetime]:
    """Every 30-min start from opening until closing-30."""
    t = datetime.combine(day, sched.start_time)
    end = datetime.combine(day, sched.end_time)
    out = []
    while t + timedelta(minutes=SLOT_MINUTES) <= end:
        out.append(t)
        t += timedelta(minutes=SLOT_MINUTES)
    return out


def _booked_starts(db, doctor_id: int, day: date, ignore_appt_id=None) -> set[datetime]:
    start = datetime.combine(day, datetime.min.time())
    q = select(Appointment).where(
        Appointment.doctor_id == doctor_id, Appointment.status == "BOOKED",
        Appointment.start_at >= start, Appointment.start_at < start + timedelta(days=1))
    return {a.start_at for a in db.scalars(q) if a.id != ignore_appt_id}


def get_free_slots(db, doctor_id: int, day: date, ignore_appt_id=None) -> dict:
    """{'ok': True, 'slots': ['10:00', ...]}  or  {'ok': False, 'reason': ..., 'working_days': [...]}"""
    if day.weekday() >= 5:
        return {"ok": False, "reason": "CLINIC_CLOSED", "working_days": working_days(db, doctor_id)}
    sched = _schedule(db, doctor_id, day)
    if not sched:
        return {"ok": False, "reason": "DOCTOR_OFF", "working_days": working_days(db, doctor_id)}
    if day < CLINIC_TODAY:
        return {"ok": False, "reason": "PAST", "working_days": working_days(db, doctor_id)}
    booked = _booked_starts(db, doctor_id, day, ignore_appt_id)
    free = [s for s in _all_slots(sched, day) if s > CLINIC_NOW and s not in booked]
    return {"ok": True, "slots": [s.strftime("%H:%M") for s in free]}


def check_slot(db, doctor_id: int, start: datetime, ignore_appt_id=None) -> dict:
    """Every rule the backend enforces before saving."""
    day = start.date()
    if day.weekday() >= 5:
        return {"ok": False, "reason": "CLINIC_CLOSED"}
    sched = _schedule(db, doctor_id, day)
    if not sched:
        return {"ok": False, "reason": "DOCTOR_OFF", "working_days": working_days(db, doctor_id)}
    if start.minute not in (0, 30) or start.second != 0:
        return {"ok": False, "reason": "NOT_ON_SLOT"}
    if start not in _all_slots(sched, day):
        return {"ok": False, "reason": "OUTSIDE_HOURS",
                "hours": f"{sched.start_time:%H:%M}-{sched.end_time:%H:%M}"}
    if start <= CLINIC_NOW:
        return {"ok": False, "reason": "PAST"}
    if start in _booked_starts(db, doctor_id, day, ignore_appt_id):
        return {"ok": False, "reason": "SLOT_TAKEN"}
    return {"ok": True}


def nearest_free_slots(db, doctor_id: int, start: datetime, n: int = 3, ignore_appt_id=None) -> list[datetime]:
    """Free slots closest to the asked time: same day first, then the doctor's next working days."""
    result: list[datetime] = []
    day = start.date()
    for offset in range(0, 15):
        d = day + timedelta(days=offset)
        info = get_free_slots(db, doctor_id, d, ignore_appt_id)
        if not info["ok"]:
            continue
        slots = [datetime.combine(d, datetime.strptime(s, "%H:%M").time()) for s in info["slots"]]
        wanted = datetime.combine(d, start.time())       # same time of day on that date
        slots.sort(key=lambda s: abs((s - wanted).total_seconds()))
        result.extend(slots[: n - len(result)])
        if len(result) >= n:
            break
    return result
