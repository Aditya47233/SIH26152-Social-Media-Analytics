#!/usr/bin/env bash
set -e
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q
echo "Done. Run: .venv/bin/python app.py  then open http://localhost:8000"
