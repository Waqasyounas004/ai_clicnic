import os
from datetime import date, datetime, time
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")   # backend/.env

DATABASE_URL = os.getenv("DATABASE_URL", "").strip() or "sqlite:///./clinic.db"
# Neon/Supabase give "postgres://" or "postgresql://"; SQLAlchemy + psycopg 3 needs this prefix
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

SESSION_SECRET = os.getenv("SESSION_SECRET", "dev-secret-change-me")

# Password given to the demo users created by the seed (local hash + Supabase Auth)
SEED_PASSWORD = os.getenv("SEED_PASSWORD", "")

# Supabase Auth (login is checked against Supabase; roles stay in our own users table)
SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "").strip()
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY", "").strip()  # server only, never send to browser
USE_SUPABASE_AUTH = bool(SUPABASE_URL and SUPABASE_ANON_KEY)
# true = if Supabase Auth is down/unconfigured or rejects, also try the local bcrypt password
AUTH_FALLBACK_LOCAL = os.getenv("AUTH_FALLBACK_LOCAL", "true").strip().lower() in ("1", "true", "yes")

# The ONLY place the clinic date is read
CLINIC_TODAY: date = date.fromisoformat(os.getenv("CLINIC_TODAY", "2026-12-15"))
CLINIC_NOW: datetime = datetime.combine(CLINIC_TODAY, time(9, 0))
