# Phone Order Agent (POC)

## Stage 0
- Create venv, install deps
- Run: `uvicorn app.main:app --reload`
- Check: `curl http://localhost:8000/health` => `{"ok": true}`

## Stage 1
- Start Postgres: `docker compose up -d`
- Smoke test: `python scripts/db_smoketest.py` => PASS
