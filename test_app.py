import os, tempfile
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
from fastapi.testclient import TestClient
import app as m
c = TestClient(m.app)

def test_flow():
    assert c.get("/api/health").json()["status"] == "ok"
    assert c.get("/").status_code == 200
    assert c.post("/api/seed").json()["ingested"] > 0
    s = c.get("/api/sentiment").json(); assert s["total"] > 0 and s["timeline"] and s["emotions"]
    d = c.get("/api/demographics").json(); assert d["users"] > 0 and d["age"]
    t = c.get("/api/trends").json(); assert t and t[0]["tag"].startswith("#")
    n = c.get("/api/network").json(); assert n["nodes"] and n["edges"]
    assert c.post("/api/reset").json()["ok"]
    assert c.get("/api/trends").json() == []

def test_sarcasm_and_ingest():
    c.post("/api/reset")
    assert c.post("/api/ingest", json=[{"author": "a", "text": "Oh great, another outage. Yeah right"}]).json()["ingested"] == 1
    p = m.allposts()[0]; assert p["emotion"] == "sarcasm" and p["score"] < 0
    assert c.post("/api/ingest", json=[{"text": "x"}]).status_code == 422

def test_collectors_need_keys():
    os.environ.pop("TELEGRAM_BOT_TOKEN", None)
    assert c.post("/api/collect/telegram").status_code == 400
    assert c.post("/api/collect/foo").status_code == 404

def test_upload_csv_and_json():
    c.post("/api/reset")
    csv_text = "author,date,text\nz,2026-11-30 10:00:00,I love this #Win\nq,30/11/2026,Terrible #Fail\n"
    assert c.post("/api/upload", json={"filename": "a.csv", "content": csv_text}).json()["ingested"] == 2
    assert c.post("/api/upload", json={"filename": "a.json", "content": '[{"tweet":"great day","user":"u"}]'}).json()["ingested"] == 1
    assert c.post("/api/upload", json={"filename": "x.csv", "content": "a,b\n1,2\n"}).status_code == 400
    assert len(c.get("/api/posts").json()) == 3
