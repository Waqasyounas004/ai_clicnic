"""Thin Supabase Auth (GoTrue) client using only the standard library.

- sign_in(): checks email + password against Supabase Auth (publishable / anon key)
- create_user(): admin-creates a confirmed user (secret / service_role key), used by the seed
"""
import json
import urllib.error
import urllib.request

from app.config import SUPABASE_URL, SUPABASE_ANON_KEY, SUPABASE_SERVICE_KEY

TIMEOUT = 8  # seconds


class SupabaseUnavailable(Exception):
    """Supabase could not be reached or answered with a server error."""


def is_configured() -> bool:
    return bool(SUPABASE_URL and SUPABASE_ANON_KEY)


def admin_configured() -> bool:
    return bool(SUPABASE_URL and SUPABASE_SERVICE_KEY)


def _request(path: str, key: str, body: dict) -> tuple[int, dict]:
    req = urllib.request.Request(
        f"{SUPABASE_URL}/auth/v1{path}",
        data=json.dumps(body).encode(),
        method="POST",
        headers={
            "apikey": key,
            # New sb_publishable_/sb_secret_ keys are accepted here only when equal to apikey
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            data = json.loads(e.read() or b"{}")
        except ValueError:
            data = {}
        return e.code, data
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise SupabaseUnavailable(str(e)) from e


def _message(data: dict) -> str:
    return data.get("msg") or data.get("message") or data.get("error_description") or data.get("error") or ""


def sign_in(email: str, password: str) -> bool:
    """True = correct credentials, False = rejected. Raises SupabaseUnavailable on outage/5xx."""
    status, _ = _request("/token?grant_type=password", SUPABASE_ANON_KEY,
                         {"email": email, "password": password})
    if status == 200:
        return True
    if status >= 500 or status == 429:
        raise SupabaseUnavailable(f"HTTP {status}")
    return False


def create_user(email: str, password: str, name: str, role: str) -> str:
    """Returns 'created', 'already exists' or 'FAILED (...)'."""
    try:
        status, data = _request("/admin/users", SUPABASE_SERVICE_KEY, {
            "email": email,
            "password": password,
            "email_confirm": True,
            "user_metadata": {"name": name, "role": role},
        })
    except SupabaseUnavailable as e:
        return f"FAILED (network: {e})"
    if status in (200, 201):
        return "created"
    msg = _message(data)
    if status == 422 or "already" in msg.lower() or data.get("error_code") == "email_exists":
        return "already exists"
    return f"FAILED ({status}) {msg}".strip()
