import importlib
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from app.config import SESSION_SECRET
from app.seed import seed_all, sync_supabase_auth_users

# Website files live in <project>/frontend, served at /static
STATIC = Path(__file__).resolve().parents[2] / "frontend"



@asynccontextmanager
async def lifespan(app: FastAPI):
    if seed_all():      # creates tables; seeds only when the DB is empty
        sync_supabase_auth_users()
    yield


app = FastAPI(title="ShifaCare Clinic Booking", lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=SESSION_SECRET, same_site="lax", max_age=60 * 60 * 24 * 7)


# Routers: A's are always there; B's (chat, confirm) load as soon as B adds the files
for name in ["auth_routes", "patient", "admin", "chat", "confirm"]:
    try:
        module = importlib.import_module(f"app.routers.{name}")
        app.include_router(module.router)
    except ModuleNotFoundError as e:
        if e.name != f"app.routers.{name}":
            raise
        print(f"[startup] router '{name}' not added yet")

app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def login_page():
    return FileResponse(STATIC / "login.html")


@app.get("/patient")
def patient_page():
    return FileResponse(STATIC / "patient.html")


@app.get("/reception")
def reception_page():
    return FileResponse(STATIC / "reception.html")


@app.get("/health")
def health():
    return {"ok": True}
