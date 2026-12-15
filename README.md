# ai_clicnic — ShifaCare Clinic Booking

```
backend/    FastAPI app (Supabase Postgres + Supabase Auth)
frontend/   Website: login, reception, patient pages
```

## Run locally
```
python -m venv .venv
.venv\Scripts\activate
pip install -r backend/requirements.txt
cd backend
copy .env.example .env      # fill in DATABASE_URL, SUPABASE_*, SESSION_SECRET, SEED_PASSWORD
python -m app.seed
python test_rules.py
uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000/

Demo data lives in `backend/data/seed_data.json`.
