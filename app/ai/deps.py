"""Single import point for Person A's functions.

Each module falls back to app.stubs on its own, so the real code is used as soon
as that file exists, even if the others are still missing.
Delete the fallbacks once all of Person A's code is live.
"""
import logging

log = logging.getLogger(__name__)

try:
    from app.clinic import CLINIC_NOW, CLINIC_TODAY, format_full, resolve_date
except ImportError:
    log.warning("app.clinic missing: using stubs")
    from app.stubs import CLINIC_NOW, CLINIC_TODAY, format_full, resolve_date

try:
    from app.slots import check_slot, get_free_slots, nearest_free_slots
except ImportError:
    log.warning("app.slots missing: using stubs")
    from app.stubs import check_slot, get_free_slots, nearest_free_slots

try:
    from app.appointments import book, cancel, find_doctor, get_my_appointments, reschedule
except ImportError:
    log.warning("app.appointments missing: using stubs")
    from app.stubs import book, cancel, find_doctor, get_my_appointments, reschedule

try:
    from app.auth import require_patient
except ImportError:
    log.warning("app.auth missing: using stubs")
    from app.stubs import require_patient

try:
    from app.db import get_db
except ImportError:
    log.warning("app.db missing: using stubs")
    from app.stubs import get_db

try:
    from app.models import PendingAction
except ImportError:
    log.warning("app.models missing: pending actions kept in memory")
    PendingAction = None

__all__ = [
    "PendingAction",
    "CLINIC_NOW", "CLINIC_TODAY", "format_full", "resolve_date",
    "check_slot", "get_free_slots", "nearest_free_slots",
    "book", "cancel", "find_doctor", "get_my_appointments", "reschedule",
    "require_patient", "get_db",
]
