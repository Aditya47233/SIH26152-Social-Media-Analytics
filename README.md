# SIH26152 Social Media Analytics (NTRO)

FastAPI backend + dashboard covering: time-stamped storage, sentiment/emotion (incl. sarcasm), demographic profiling,
trend velocity + projection, and influence/spread network analysis.

## Quick start in VS Code
1. File → Open Folder → this folder (install the Python extension if prompted).
2. Terminal → Run Task → **Setup (create venv + install)** (or run `setup.bat` / `./setup.sh`).
3. Press **F5** ("Run Analytics Server") and open http://localhost:8000, then click **Load demo data**.
4. Tests: Terminal → Run Task → **Run tests**.

## Run locally (terminal)
    python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    python app.py            # http://localhost:8000  -> click "Load demo data"
    pytest -q                # tests
Docs: http://localhost:8000/docs

## Real data
- POST /api/ingest with JSON posts (platform, author, text, ts, bio, location, reply_to).
- POST /api/collect/telegram (env TELEGRAM_BOT_TOKEN) and /api/collect/x?query=... (env X_BEARER_TOKEN).
  These need your own credentials and were not run against live APIs.
- /api/seed creates SYNTHETIC demo data only.

## Limits
Sentiment/demographics are rule-based heuristics (no ML model); replace analyze()/bracket() in app.py for production.
