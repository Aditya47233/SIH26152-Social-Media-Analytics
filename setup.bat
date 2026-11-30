@echo off
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m pytest -q
echo Done. Run: .venv\Scripts\python app.py  then open http://localhost:8000
