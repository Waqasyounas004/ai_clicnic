"""Run: python test_rules.py   (uses DATABASE_URL from .env; resets demo data first)"""
from datetime import date, datetime
from app.db import SessionLocal
from app.seed import seed_all, reset_demo_data
from app.slots import get_free_slots, check_slot, nearest_free_slots
from app.appointments import find_doctor, book, reschedule, cancel, get_my_appointments
from app.models import User
from sqlalchemy import select

seed_all()
db = SessionLocal()
reset_demo_data(db)
nadia, kashif, amna = (find_doctor(db, w).id for w in ["nadia", "dentist", "child"])
uid = {u.email.split("@")[0]: u.id for u in db.scalars(select(User))}
ok = 0

def check(name, cond):
    global ok
    print(("PASS " if cond else "FAIL ") + name)
    ok += cond

check("Saturday closed", get_free_slots(db, nadia, date(2026, 12, 19))["reason"] == "CLINIC_CLOSED")
r = get_free_slots(db, kashif, date(2026, 12, 15))
check("Kashif off on Tuesday", r["reason"] == "DOCTOR_OFF" and r["working_days"] == ["Mon", "Wed", "Fri"])
check("Nadia Thu 17: 11:00 taken by Bilal", "11:00" not in get_free_slots(db, nadia, date(2026, 12, 17))["slots"])
k = get_free_slots(db, kashif, date(2026, 12, 16))["slots"]
check("Kashif Wed 16: 16:00 taken, last 17:30", "16:00" not in k and k[-1] == "17:30" and k[0] == "15:00")
a = get_free_slots(db, amna, date(2026, 12, 15))["slots"]
check("Amna today: 11:00 to 13:30", a[0] == "11:00" and a[-1] == "13:30")
check("Nadia last slot 12:30", get_free_slots(db, nadia, date(2026, 12, 18))["slots"][-1] == "12:30")
check("13:00 outside hours", check_slot(db, nadia, datetime(2026, 12, 18, 13, 0))["reason"] == "OUTSIDE_HOURS")
check("10:15 not on slot", check_slot(db, nadia, datetime(2026, 12, 18, 10, 15))["reason"] == "NOT_ON_SLOT")
check("Past date refused", check_slot(db, nadia, datetime(2026, 12, 14, 10, 0))["reason"] == "PAST")

bilal_appt = get_my_appointments(db, uid["bilal"])[0]["id"]
r = reschedule(db, uid["bilal"], bilal_appt, datetime(2026, 12, 18, 11, 0))
check("Bilal moved to Fri 18 Dec 11:00", r["ok"])
check("Old slot Thu 11:00 free again", "11:00" in get_free_slots(db, nadia, date(2026, 12, 17))["slots"])
r = book(db, uid["hira"], nadia, datetime(2026, 12, 18, 11, 0))
check("Hira double booking blocked", r == {"ok": False, "reason": "SLOT_TAKEN"})
alts = nearest_free_slots(db, nadia, datetime(2026, 12, 18, 11, 0))
check("Nearest slots 10:30/11:30 first", [f"{s:%H:%M}" for s in alts][:2] in (["10:30", "11:30"], ["11:30", "10:30"]))
check("Hira books 11:30", book(db, uid["hira"], nadia, datetime(2026, 12, 18, 11, 30))["ok"])
check("Usama cannot cancel Bilal's", cancel(db, uid["usama"], bilal_appt)["ok"] is False)
check("Bilal cancels own", cancel(db, uid["bilal"], bilal_appt)["ok"])
check("Cancelled slot is bookable", book(db, uid["usama"], nadia, datetime(2026, 12, 18, 11, 0))["ok"])
alts = nearest_free_slots(db, nadia, datetime(2026, 12, 19, 11, 0))
check("Saturday request -> Monday 21 slots", alts and alts[0].date() == date(2026, 12, 21))
reset_demo_data(db)
check("Reset restores 3 appointments", sum(len(get_my_appointments(db, i)) for i in uid.values()) == 3)
print(f"\n{ok} checks passed")
