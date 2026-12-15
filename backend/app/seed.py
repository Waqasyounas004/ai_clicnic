import json
from datetime import datetime, time
from pathlib import Path
import bcrypt
from sqlalchemy import select, delete
from app import supabase_auth
from app.config import SEED_PASSWORD
from app.db import Base, engine, SessionLocal
from app.models import User, Doctor, DoctorSchedule, Appointment, PendingAction, ChatMessage

SEED_FILE = Path(__file__).resolve().parent.parent / "data" / "seed_data.json"


def load_seed() -> dict:
    """All demo data (users, doctors, schedules, appointments) lives in data/seed_data.json."""
    return json.loads(SEED_FILE.read_text(encoding="utf-8"))


def _seed_password() -> str:
    if not SEED_PASSWORD:
        raise SystemExit("SEED_PASSWORD is not set in .env")
    return SEED_PASSWORD


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


def insert_seed_appointments(db):
    users = {u.email: u.id for u in db.scalars(select(User))}
    doctors = {d.name: d.id for d in db.scalars(select(Doctor))}
    for a in load_seed()["appointments"]:
        db.add(Appointment(patient_id=users[a["patient"]], doctor_id=doctors[a["doctor"]],
                           start_at=datetime.fromisoformat(a["start"]), status="BOOKED",
                           reason=a.get("reason")))


def sync_supabase_auth_users():
    """Make sure the 5 demo users exist (confirmed) in Supabase Auth. Safe to run again."""
    if not supabase_auth.admin_configured():
        print("[seed] Supabase Auth skipped: SUPABASE_URL / SUPABASE_SERVICE_KEY not set")
        return
    for u in load_seed()["users"]:
        try:
            new_id = supabase_auth.ensure_user(u["email"], _seed_password(), u["name"], u["role"])
            print(f"[seed] Supabase Auth {u['email']}: {'created' if new_id else 'already exists'}")
        except Exception as e:      # never crash the app because of this
            print(f"[seed] Supabase Auth {u['email']}: FAILED {e}")


def seed_all():
    """Create tables; fill users/doctors/appointments only if the DB is empty."""
    Base.metadata.create_all(engine)
    sync_supabase_auth_users()      # safe on every start: existing users are skipped
    with SessionLocal() as db:
        if db.scalar(select(User).limit(1)):
            return False
        data = load_seed()
        pw = hash_password(_seed_password())
        for u in data["users"]:
            db.add(User(email=u["email"].lower(), name=u["name"], role=u["role"], password_hash=pw))
        for doc in data["doctors"]:
            d = Doctor(name=doc["name"], speciality=doc["speciality"],
                       keywords=",".join(doc.get("keywords", [])))
            db.add(d)
            db.flush()
            start, end = time.fromisoformat(doc["start"]), time.fromisoformat(doc["end"])
            for wd in doc["weekdays"]:   # 0=Mon ... 6=Sun
                db.add(DoctorSchedule(doctor_id=d.id, weekday=wd, start_time=start, end_time=end))
        db.flush()
        insert_seed_appointments(db)
        db.commit()
    return True


def reset_demo_data(db):
    """Delete all appointments, pending actions and chats; restore the 3 seed appointments."""
    db.execute(delete(PendingAction))
    db.execute(delete(ChatMessage))
    db.execute(delete(Appointment))
    db.flush()
    insert_seed_appointments(db)
    db.commit()


if __name__ == "__main__":
    seed_all()
    print("Seeded.")
