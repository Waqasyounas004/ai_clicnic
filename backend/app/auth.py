import bcrypt
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from app import supabase_auth
from app.config import AUTH_FALLBACK_LOCAL
from app.db import get_db
from app.models import User


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), hashed.encode())
    except ValueError:
        return False


def authenticate(db, email: str, password: str) -> User | None:
    """Password is checked by Supabase Auth; the role comes from our users table.
    With AUTH_FALLBACK_LOCAL=true the local bcrypt hash is tried if Supabase is down or rejects."""
    email = email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if not user:
        return None
    if supabase_auth.is_configured():
        try:
            auth_id = supabase_auth.sign_in(email, password)
            if auth_id:
                if user.auth_id != auth_id:      # remember the Supabase Auth user id
                    user.auth_id = auth_id
                    db.commit()
                return user
        except supabase_auth.SupabaseUnavailable as e:
            print(f"[auth] Supabase unavailable: {e}")
        if not AUTH_FALLBACK_LOCAL:
            return None
    if verify_password(password, user.password_hash):
        return user
    return None


def current_user(request: Request, db=Depends(get_db)) -> User:
    uid = request.session.get("user_id")
    user = db.get(User, uid) if uid else None
    if not user:
        raise HTTPException(status_code=401, detail="Please log in")
    return user


def require_patient(user: User = Depends(current_user)) -> User:
    if user.role != "PATIENT":
        raise HTTPException(status_code=403, detail="Patients only")
    return user


def require_reception(user: User = Depends(current_user)) -> User:
    if user.role != "RECEPTION":
        raise HTTPException(status_code=403, detail="Reception only")
    return user
