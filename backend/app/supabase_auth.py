"""Supabase Auth (GoTrue) API calls.

- sign_in(): checks email + password with the publishable / anon key, returns the Supabase user id
- ensure_user(): admin-creates a confirmed user with the secret / service_role key (used by the seed)
"""
import httpx

from app.config import SUPABASE_URL, SUPABASE_ANON_KEY, SUPABASE_SERVICE_KEY, USE_SUPABASE_AUTH

TIMEOUT = 8  # seconds


class SupabaseUnavailable(Exception):
    """Supabase could not be reached, or answered with a server error / rate limit."""


def is_configured() -> bool:
    return USE_SUPABASE_AUTH


def admin_configured() -> bool:
    return bool(SUPABASE_URL and SUPABASE_SERVICE_KEY)


def _headers(key: str) -> dict:
    # New sb_publishable_/sb_secret_ keys are accepted as Bearer only when equal to apikey
    return {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}


def _post(path: str, key: str, body: dict) -> httpx.Response:
    try:
        return httpx.post(f"{SUPABASE_URL}/auth/v1{path}", json=body, headers=_headers(key), timeout=TIMEOUT)
    except httpx.HTTPError as e:
        raise SupabaseUnavailable(str(e) or type(e).__name__) from e


class SupabaseRejected(Exception):
    """Supabase refused the request (e.g. weak_password, invalid email). .code has the error_code."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(f"{status} {message}".strip())
        self.status, self.code, self.message = status, code, message


def _json(r: httpx.Response) -> dict:
    try:
        d = r.json()
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def _message(r: httpx.Response) -> str:
    d = _json(r)
    if not d:
        return r.text[:200]
    return d.get("msg") or d.get("message") or d.get("error_description") or d.get("error") or ""


def sign_in(email: str, password: str) -> str | None:
    """Supabase user id if the password is right, None if rejected.
    Raises SupabaseUnavailable on network errors, 5xx or 429."""
    r = _post("/token?grant_type=password", SUPABASE_ANON_KEY, {"email": email, "password": password})
    if r.status_code == 200:
        return r.json().get("user", {}).get("id")
    if r.status_code >= 500 or r.status_code == 429:
        raise SupabaseUnavailable(f"HTTP {r.status_code}")
    return None


def ensure_user(email: str, password: str, name: str, role: str) -> str | None:
    """Create a confirmed Supabase Auth user. Returns its new id, or None if it already exists.
    Raises SupabaseRejected (e.g. 401 wrong key, weak_password) or SupabaseUnavailable."""
    r = _post("/admin/users", SUPABASE_SERVICE_KEY, {
        "email": email,
        "password": password,
        "email_confirm": True,
        "user_metadata": {"name": name, "role": role},
    })
    if r.status_code in (200, 201):
        return r.json().get("id")
    if r.status_code >= 500 or r.status_code == 429:
        raise SupabaseUnavailable(f"HTTP {r.status_code}")
    code, msg = _json(r).get("error_code", "") or "", _message(r)
    if code in ("email_exists", "user_already_exists") or "already" in msg.lower():
        return None
    raise SupabaseRejected(r.status_code, code, msg)
