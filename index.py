"""Vercel entrypoint: exposes the FastAPI `app` from backend/app/main.py.

The backend imports itself as `app.*` (e.g. `from app.config import ...`), so backend/ must be on
sys.path. The path is built from this file's location, never from the current working directory.
Local run from the repo root:  uvicorn index:app
"""
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.main import app  # noqa: E402

__all__ = ["app"]
