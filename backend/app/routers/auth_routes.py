from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from app.db import get_db
from app.auth import authenticate, current_user
from app.clinic import clinic_date_label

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
