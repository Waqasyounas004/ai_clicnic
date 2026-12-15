"""Single import point for Person A's code. No fallback: a missing module must fail loudly."""
from app.appointments import book, cancel, find_doctor, get_my_appointments, list_doctors, reschedule
from app.auth import require_patient
from app.clinic import CLINIC_NOW, CLINIC_TODAY, format_full, format_short, parse_time, resolve_date
from app.db import get_db
from app.models import ChatMessage, PendingAction
from app.slots import check_slot, get_free_slots, nearest_free_slots

__all__ = [
    "book", "cancel", "find_doctor", "get_my_appointments", "list_doctors", "reschedule",
    "require_patient",
    "CLINIC_NOW", "CLINIC_TODAY", "format_full", "format_short", "parse_time", "resolve_date",
    "get_db",
    "ChatMessage", "PendingAction",
    "check_slot", "get_free_slots", "nearest_free_slots",
]
