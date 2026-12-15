from datetime import date, datetime, timedelta
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from app.db import get_db
from app.auth import require_reception
from app.models import Appointment
from app.appointments import appt_to_dict, list_doctors
from app.seed import reset_demo_data

router = APIRouter(prefix="/api/admin")


@router.get("/appointments")
def all_appointments(doctor_id: int | None = None, date_: date | None = Query(None, alias="date"),
                     user=Depends(require_reception), db=Depends(get_db)):
    q = select(Appointment).order_by(Appointment.start_at, Appointment.doctor_id)
    if doctor_id:
        q = q.where(Appointment.doctor_id == doctor_id)
    if date_:
        start = datetime.combine(date_, datetime.min.time())
        q = q.where(Appointment.start_at >= start, Appointment.start_at < start + timedelta(days=1))
    return {"appointments": [appt_to_dict(a) for a in db.scalars(q)]}


@router.get("/doctors")
def doctors(user=Depends(require_reception), db=Depends(get_db)):
    return {"doctors": list_doctors(db)}


@router.post("/reset")
def reset(user=Depends(require_reception), db=Depends(get_db)):
    reset_demo_data(db)
    return {"ok": True, "message": "Demo data reset"}
