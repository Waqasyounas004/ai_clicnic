import re
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from app import supabase_auth
from app.db import get_db
from app.auth import authenticate, current_user
from app.clinic import clinic_date_label
from app.models import User
from app.seed import hash_password

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD = 8

router = APIRouter(prefix="/api")


class LoginIn(BaseModel):
    email: str
    password: str


@router.post("/login")
def login(body: LoginIn, request: Request, db=Depends(get_db)):
    user = authenticate(db, body.email, body.password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid email or password")
    request.session.clear()
    request.session["user_id"] = user.id
    return {"role": user.role, "name": user.name}


class SignupIn(BaseModel):
    name: str
    email: str
    password: str


@router.post("/signup")
def signup(body: SignupIn, request: Request, db=Depends(get_db)):
    """New accounts are always PATIENT. The login is created in Supabase Auth (confirmed),
    and a matching row in our users table holds the role."""
    name, email, password = body.name.strip(), body.email.strip().lower(), body.password
    if not (2 <= len(name) <= 100):
        raise HTTPException(status_code=400, detail="Please enter your full name")
    if not EMAIL_RE.match(email) or len(email) > 200:
        raise HTTPException(status_code=400, detail="Please enter a valid email")
    if len(password) < MIN_PASSWORD:
        raise HTTPException(status_code=400, detail=f"Password must be at least {MIN_PASSWORD} characters")
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists. Please log in.")

    auth_id = None
    if supabase_auth.admin_configured():
        try:
            auth_id = supabase_auth.ensure_user(email, password, name, "PATIENT")
        except supabase_auth.SupabaseUnavailable as e:
            print(f"[signup] Supabase unavailable: {e}")
            raise HTTPException(status_code=503, detail="Sign up is not available right now. Try again.")
        except supabase_auth.SupabaseRejected as e:
            print(f"[signup] Supabase rejected {email}: {e}")
            raise HTTPException(status_code=400, detail=e.message or "Could not create the account")
        if auth_id is None:      # exists in Supabase Auth but not in our table
            raise HTTPException(status_code=409, detail="An account with this email already exists. Please log in.")

    user = User(email=email, name=name, role="PATIENT", password_hash=hash_password(password), auth_id=auth_id)
    db.add(user)
    db.commit()
    request.session.clear()
    request.session["user_id"] = user.id
    return {"role": user.role, "name": user.name}


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@router.get("/me")
def me(user=Depends(current_user)):
    return {"id": user.id, "name": user.name, "role": user.role, "clinic_date": clinic_date_label()}


@router.get("/clinic-date")
def clinic_date():
    return {"clinic_date": clinic_date_label()}
