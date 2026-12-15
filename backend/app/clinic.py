import re
from datetime import date, datetime, timedelta
from app.config import CLINIC_TODAY, CLINIC_NOW

WEEKDAYS = {
    "monday": 0, "mon": 0, "tuesday": 1, "tue": 1, "tues": 1, "wednesday": 2, "wed": 2,
    "thursday": 3, "thu": 3, "thurs": 3, "friday": 4, "fri": 4,
    "saturday": 5, "sat": 5, "sunday": 6, "sun": 6,
    # Roman Urdu
    "peer": 0, "pir": 0, "somwar": 0, "mangal": 1, "budh": 2, "jumerat": 3, "jumeraat": 3,
    "jumma": 4, "juma": 4, "hafta": 5, "itwar": 6, "itwaar": 6,
}
MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def clinic_date_label() -> str:
    return CLINIC_TODAY.strftime("%a %d %b %Y")          # "Tue 15 Dec 2026"


def resolve_date(word: str) -> date | None:
    """Turn words like 'friday', 'kal', 'parson', '2026-12-18', '18 dec' into a date."""
    if not word:
        return None
    w = word.strip().lower()
    # ISO date
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", w)
    if m:
        return date(int(m[1]), int(m[2]), int(m[3]))
    # "18 dec", "18 december", "dec 18"
    m = re.search(r"(\d{1,2})\s*(?:st|nd|rd|th)?\s+([a-z]{3})", w) or re.search(r"([a-z]{3})[a-z]*\s+(\d{1,2})", w)
    if m:
        a, b = m.groups()
        day_s, mon_s = (a, b) if a.isdigit() else (b, a)
        if mon_s[:3] in MONTHS:
            return date(CLINIC_TODAY.year, MONTHS[mon_s[:3]], int(day_s))
    if re.search(r"day after tomorrow|\bparso[n]?\b", w):
        return CLINIC_TODAY + timedelta(days=2)
    if re.search(r"\btomorrow\b|\bkal\b", w):
        return CLINIC_TODAY + timedelta(days=1)
    if re.search(r"\btoday\b|\baaj\b|\baj\b", w):
        return CLINIC_TODAY
    for name, wd in WEEKDAYS.items():
        if re.search(rf"\b{name}\b", w):
            ahead = (wd - CLINIC_TODAY.weekday()) % 7
            if ahead == 0:
                ahead = 7          # "Tuesday" said on a Tuesday = next Tuesday
            return CLINIC_TODAY + timedelta(days=ahead)
    return None


def format_full(dt: datetime) -> str:
    return f"{dt:%A} {dt.day} {dt:%B %Y} at {dt:%H:%M}"   # "Friday 18 December 2026 at 11:00"


def format_short(dt: datetime) -> str:
    return f"{dt:%a} {dt.day} {dt:%b %H:%M}"               # "Fri 18 Dec 11:00"


def parse_time(t: str) -> tuple[int, int] | None:
    """'11', '11:30', '4 pm', '4pm', '16:00' -> (hour, minute). Bare 1-7 = afternoon."""
    if t is None:
        return None
    s = str(t).strip().lower().replace(".", ":")
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", s)
    if not m:
        return None
    h, mi, ap = int(m[1]), int(m[2] or 0), m[3]
    if ap == "pm" and h < 12:
        h += 12
    elif ap == "am" and h == 12:
        h = 0
    elif ap is None and 1 <= h <= 7:
        h += 12
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        return None
    return h, mi
