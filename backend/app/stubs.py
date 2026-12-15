"""Fake versions of Person A's functions, used until the real modules exist.

Same signatures and return shapes as the agreed contracts. Data lives in memory,
so book/reschedule/cancel work for local testing but reset on restart.
Only the seed appointments are taken.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

# ---------------------------------------------------------------- app.clinic
CLINIC_TODAY: date = date(2026, 12, 15)            # Tuesday
CLINIC_NOW: datetime = datetime(2026, 12, 15, 9, 0)

_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_SHORT = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def resolve_date(word: str) -> date | None:
    """'friday'->2026-12-18, 'kal'->16, 'parson'->17, '2026-12-18' -> that date."""
    if not word:
        return None
    w = word.strip().lower()
    if w in ("today", "aaj"):
        return CLINIC_TODAY
    if w in ("tomorrow", "kal"):
        return CLINIC_TODAY + timedelta(days=1)
    if w in ("parson", "day after tomorrow"):
        return CLINIC_TODAY + timedelta(days=2)
    for i, name in enumerate(_WEEKDAYS):
        if w in (name, name[:3]):
            # next occurrence, strictly after today ("tuesday" on a Tuesday = next week)
            return CLINIC_TODAY + timedelta(days=(i - CLINIC_TODAY.weekday()) % 7 or 7)
    try:
        return date.fromisoformat(w)
    except ValueError:
        pass
    for fmt in ("%d %B %Y", "%d %b %Y", "%d %B", "%d %b"):
        try:
            d = datetime.strptime(w, fmt).date()
            return d if "%Y" in fmt else d.replace(year=CLINIC_TODAY.year)
        except ValueError:
            continue
    return None


def format_full(dt: datetime) -> str:
    """-> 'Friday 18 December 2026 at 11:00'"""
    return f"{dt:%A} {dt.day} {dt:%B %Y} at {dt:%H:%M}"


# ---------------------------------------------------------------- app.models (minimal)
@dataclass
class User:
    id: int
    name: str
    email: str
    role: str = "patient"


@dataclass
class Doctor:
    id: int
    name: str
    specialty: str
    days: tuple[int, ...]       # weekday numbers, Mon=0
    start: time
    end: time                   # last slot starts at end - 30 min


_DOCTORS = {
    1: Doctor(1, "Dr. Nadia Rehman", "General Physician", (0, 1, 2, 3, 4), time(10), time(13)),
    2: Doctor(2, "Dr. Kashif Mir", "Dentist", (0, 2, 4), time(15), time(18)),
    3: Doctor(3, "Dr. Amna Farooq", "Paediatrician", (1, 3), time(11), time(14)),
}

_USERS = {
    2: User(2, "Bilal", "bilal@example.com"),
    3: User(3, "Usama", "usama@example.com"),
    4: User(4, "Rabia", "rabia@example.com"),
}

# Seed appointments only. status: BOOKED | CANCELLED
_APPTS: list[dict] = [
    {"id": 1, "patient_id": 2, "doctor_id": 1, "start": datetime(2026, 12, 17, 11, 0), "status": "BOOKED"},
    {"id": 2, "patient_id": 3, "doctor_id": 2, "start": datetime(2026, 12, 16, 16, 0), "status": "BOOKED"},
    {"id": 3, "patient_id": 4, "doctor_id": 3, "start": datetime(2026, 12, 17, 11, 0), "status": "BOOKED"},
]

SLOT = timedelta(minutes=30)


# ---------------------------------------------------------------- app.slots
def _working_days(doc: Doctor) -> list[str]:
    return [_SHORT[d] for d in doc.days]


def _taken(doctor_id: int, start: datetime, ignore_appt_id=None) -> bool:
    return any(
        a["doctor_id"] == doctor_id and a["start"] == start and a["status"] == "BOOKED"
        and a["id"] != ignore_appt_id
        for a in _APPTS
    )


def get_free_slots(db, doctor_id: int, day: date) -> dict:
    doc = _DOCTORS[doctor_id]
    fail = {"ok": False, "working_days": _working_days(doc)}
    if day < CLINIC_TODAY:
        return {**fail, "reason": "PAST"}
    if day.weekday() >= 5:
        return {**fail, "reason": "CLINIC_CLOSED"}
    if day.weekday() not in doc.days:
        return {**fail, "reason": "DOCTOR_OFF"}
    slots = []
    t = datetime.combine(day, doc.start)
    end = datetime.combine(day, doc.end)
    while t < end:
        if t > CLINIC_NOW and not _taken(doctor_id, t):
            slots.append(f"{t:%H:%M}")
        t += SLOT
    return {"ok": True, "slots": slots}


def check_slot(db, doctor_id: int, start: datetime, ignore_appt_id=None) -> dict:
    doc = _DOCTORS[doctor_id]
    if start <= CLINIC_NOW:
        return {"ok": False, "reason": "PAST"}
    if start.weekday() >= 5:
        return {"ok": False, "reason": "CLINIC_CLOSED"}
    if start.weekday() not in doc.days:
        return {"ok": False, "reason": "DOCTOR_OFF"}
    if not (doc.start <= start.time() and start + SLOT <= datetime.combine(start.date(), doc.end)):
        return {"ok": False, "reason": "OUTSIDE_HOURS"}
    if start.minute not in (0, 30) or start.second or start.microsecond:
        return {"ok": False, "reason": "NOT_ON_SLOT"}
    if _taken(doctor_id, start, ignore_appt_id):
        return {"ok": False, "reason": "SLOT_TAKEN"}
    return {"ok": True}


def nearest_free_slots(db, doctor_id: int, start: datetime, n: int = 3) -> list[datetime]:
    """Free slots closest in time to `start` (either side, never past), returned in time order."""
    found: list[datetime] = []
    for offset in range(-7, 15):
        day = start.date() + timedelta(days=offset)
        res = get_free_slots(db, doctor_id, day)
        if res["ok"]:
            found += [datetime.combine(day, time.fromisoformat(s)) for s in res["slots"]]
    found.sort(key=lambda dt: abs(dt - start))
    return sorted(found[:n])


# ---------------------------------------------------------------- app.appointments
def _appt_dict(a: dict) -> dict:
    doc = _DOCTORS[a["doctor_id"]]
    return {
        "id": a["id"],
        "doctor_id": doc.id,
        "doctor": doc.name,
        "specialty": doc.specialty,
        "start": a["start"].isoformat(timespec="minutes"),
        "when": format_full(a["start"]),
        "status": a["status"],
    }


def _own(patient_id: int, appt_id: int) -> dict | None:
    return next(
        (a for a in _APPTS if a["id"] == appt_id and a["patient_id"] == patient_id and a["status"] == "BOOKED"),
        None,
    )


def get_my_appointments(db, patient_id: int) -> list[dict]:
    mine = [a for a in _APPTS if a["patient_id"] == patient_id and a["status"] == "BOOKED"]
    return [_appt_dict(a) for a in sorted(mine, key=lambda a: a["start"])]


def book(db, patient_id: int, doctor_id: int, start: datetime) -> dict:
    chk = check_slot(db, doctor_id, start)
    if not chk["ok"]:
        return chk
    a = {"id": max((x["id"] for x in _APPTS), default=0) + 1, "patient_id": patient_id,
         "doctor_id": doctor_id, "start": start, "status": "BOOKED"}
    _APPTS.append(a)
    return {"ok": True, "appointment": _appt_dict(a)}


def reschedule(db, patient_id: int, appt_id: int, new_start: datetime) -> dict:
    a = _own(patient_id, appt_id)
    if a is None:
        return {"ok": False, "reason": "NOT_FOUND"}
    chk = check_slot(db, a["doctor_id"], new_start, ignore_appt_id=appt_id)
    if not chk["ok"]:
        return chk
    a["start"] = new_start
    return {"ok": True, "appointment": _appt_dict(a)}


def cancel(db, patient_id: int, appt_id: int) -> dict:
    a = _own(patient_id, appt_id)
    if a is None:
        return {"ok": False, "reason": "NOT_FOUND"}
    a["status"] = "CANCELLED"
    return {"ok": True, "appointment": _appt_dict(a)}


_DOCTOR_WORDS = {
    1: {"nadia", "rehman", "general", "gp", "physician", "doctor"},
    2: {"kashif", "mir", "dentist", "dental", "teeth", "tooth", "daant"},
    3: {"amna", "farooq", "paediatrician", "pediatrician", "paediatric", "pediatric",
        "child", "children", "kid", "kids", "baby", "bacha", "bachay"},
}


def find_doctor(db, text: str) -> Doctor | None:
    words = set("".join(c if c.isalnum() else " " for c in (text or "").lower()).split())
    for doc_id, keys in _DOCTOR_WORDS.items():
        if words & (keys - {"doctor"}):
            return _DOCTORS[doc_id]
    return None


# ---------------------------------------------------------------- pending actions (no DB)
# Used by app.ai.tools / confirm when db is None. pending_id -> PendingAction-like dict.
FAKE_PENDING: dict[int, dict] = {}


# ---------------------------------------------------------------- app.auth / app.db
def require_patient(request=None) -> User:
    """Stub: always the logged-in patient Bilal (id 2)."""
    return _USERS[2]


def get_db():
    yield None
