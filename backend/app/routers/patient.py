from fastapi import APIRouter, Depends
from app.db import get_db
from app.auth import require_patient
from app.appointments import get_my_appointments

router = APIRouter(prefix="/api")


@router.get("/my-appointments")
def my_appointments(user=Depends(require_patient), db=Depends(get_db)):
    return {"appointments": get_my_appointments(db, user.id)}
