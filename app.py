import csv, io, json, os, re, random, sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional
import networkx as nx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
import connectors

BASE = Path(__file__).parent
app = FastAPI(title="SIH26152 Social Media Analytics", version="1.0")

def dbpath(): return os.environ.get("DB_PATH", str(BASE / "analytics.db"))

def q(sql, args=(), many=None):
    c = sqlite3.connect(dbpath()); c.row_factory = sqlite3.Row
    try:
        if many is not None:
            c.executemany(sql, many); c.commit(); return []
        cur = c.execute(sql, args); c.commit(); return [dict(r) for r in cur.fetchall()]
    finally:
        c.close()

def init():
    q("""CREATE TABLE IF NOT EXISTS posts(id INTEGER PRIMARY KEY AUTOINCREMENT, platform TEXT, author TEXT,
         bio TEXT, location TEXT, text TEXT, ts TEXT, reply_to TEXT, score REAL, emotion TEXT)""")
    q("CREATE INDEX IF NOT EXISTS i_ts ON posts(ts)")

# ---------- NLP (rule-based, dependency-free; swap analyze() for a transformer if desired) ----------
POS = set("good great love amazing excellent support proud happy win best thanks congrats brilliant hope secure".split())
NEG = set("bad terrible hate awful worst fail angry against corrupt disaster fraud scam shame sad breach risk".split())
EMO = {"anxiety": "worried afraid scared nervous fear panic anxious risk threat breach".split(),
       "excitement": "excited thrilled wow launch finally awesome incredible amazing".split(),
       "anger": "angry outrage furious hate disgusting shame corrupt".split(),
       "support": "support agree proud thanks congrats solidarity backing".split(),
       "against": "against oppose boycott reject protest resign".split()}
SARC = re.compile(r"(yeah right|sure,? because|oh great|thanks a lot|/s\b|totally secure)", re.I)

def analyze(text):
    t = re.findall(r"[a-z']+", text.lower())
    p, n = sum(w in POS for w in t), sum(w in NEG for w in t)
    score = (p - n) / max(1, p + n)
    if SARC.search(text):
        return -max(0.5, abs(score)), "sarcasm"
    ec = {e: sum(w in ws for w in t) for e, ws in EMO.items()}
    best = max(ec, key=ec.get)
    return round(score, 2), (best if ec[best] else "neutral")

def pdt(s):
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return d.astimezone(timezone.utc).replace(tzinfo=None) if d.tzinfo else d

def now(): return datetime.now(timezone.utc).replace(tzinfo=None)

def safe_ts(s):
    if not s: return now().isoformat()
    try: return pdt(str(s)).isoformat()
    except Exception: pass
    for f in ("%a %b %d %H:%M:%S %z %Y", "%d-%m-%Y %H:%M", "%d/%m/%Y %H:%M", "%m/%d/%Y %H:%M", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            d = datetime.strptime(str(s), f)
            return (d.astimezone(timezone.utc).replace(tzinfo=None) if d.tzinfo else d).isoformat()
        except Exception: pass
    return now().isoformat()

class Post(BaseModel):
    platform: str = "X"
    author: str
    text: str
    ts: Optional[str] = None
    bio: str = ""
    location: str = ""
    reply_to: Optional[str] = None

def add_posts(items):
    rows = []
    for p in items:
        s, e = analyze(p["text"])
        ts = safe_ts(p.get("ts"))
        rows.append((p.get("platform", "X"), p["author"], p.get("bio", ""), p.get("location", ""), p["text"], ts, p.get("reply_to"), s, e))
    q("INSERT INTO posts(platform,author,bio,location,text,ts,reply_to,score,emotion) VALUES(?,?,?,?,?,?,?,?,?)", many=rows)
    return len(rows)

def allposts(): return q("SELECT * FROM posts ORDER BY ts")

# ---------- API ----------
@app.get("/")
def home(): return FileResponse(BASE / "index.html")

@app.get("/api/health")
def health(): return {"status": "ok", "posts": q("SELECT COUNT(*) n FROM posts")[0]["n"]}

@app.post("/api/ingest")
def ingest(posts: List[Post]):
    return {"ingested": add_posts([p.model_dump() for p in posts])}

FIELDS = {"text": ["text", "tweet", "content", "message", "body", "full_text", "comment", "post"],
          "author": ["author", "user", "username", "screen_name", "handle", "user_name"],
          "ts": ["ts", "date", "created_at", "timestamp", "time", "datetime"],
          "bio": ["bio", "description", "user_description"], "location": ["location", "user_location"],
          "platform": ["platform", "source"], "reply_to": ["reply_to", "in_reply_to", "in_reply_to_screen_name"]}

def norm_rows(rows):
    out = []
    for r in rows:
        low = {str(k).strip().lower(): v for k, v in r.items() if k}
        def g(f): return next((str(low[k]).strip() for k in FIELDS[f] if low.get(k) not in (None, "")), "")
        if not g("text"): continue
        out.append({"text": g("text"), "author": g("author") or "unknown", "ts": g("ts") or None, "bio": g("bio"),
                    "location": g("location"), "platform": g("platform") or "Upload", "reply_to": g("reply_to") or None})
    return out

class Upload(BaseModel):
    filename: str = ""
    content: str

@app.post("/api/upload")
def upload(u: Upload):
    """CSV or JSON of real posts. Needs a text/tweet/content column; author, date, bio, location, reply_to are optional."""
    if len(u.content) > 20_000_000: raise HTTPException(413, "file too large (max about 20 MB)")
    c = u.content.lstrip("\ufeff")
    try:
        if u.filename.lower().endswith(".json") or c.lstrip().startswith(("[", "{")):
            d = json.loads(c); rows = d if isinstance(d, list) else d.get("posts", [d])
        else:
            rows = list(csv.DictReader(io.StringIO(c)))
    except Exception as e:
        raise HTTPException(400, f"could not parse file: {e}")
    items = norm_rows([r for r in rows if isinstance(r, dict)])[:20000]
    if not items: raise HTTPException(400, "no usable rows: the file needs a text/tweet/content column")
    return {"ingested": add_posts(items)}

@app.get("/api/posts")
def posts(limit: int = 15):
    return q("SELECT platform,author,text,ts,score,emotion FROM posts ORDER BY ts DESC LIMIT ?", (max(1, min(limit, 100)),))

@app.post("/api/collect/{platform}")
def collect(platform: str, query: str = "India"):
    try:
        if platform == "telegram": items = connectors.telegram_updates()
        elif platform == "x": items = connectors.x_search(query)
        else: raise HTTPException(404, "platform must be telegram or x")
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502, f"collector failed: {e}")
    return {"ingested": add_posts(items)}

@app.post("/api/reset")
def reset():
    q("DELETE FROM posts"); return {"ok": True}

TOPICS = {
 "#CyberAlert": ["Worried about the new #CyberAlert, our systems could be at risk", "Oh great, another #CyberAlert. Yeah right, we're totally secure",
                 "Proud of the security team handling #CyberAlert, thanks!", "#CyberAlert breach is a disaster, I am against this negligence"],
 "#DigitalIndia": ["Love the progress of #DigitalIndia, amazing work", "#DigitalIndia is great but rural access is bad", "Excited for the #DigitalIndia launch finally!"],
 "#Budget2026": ["Hope #Budget2026 brings good news for students", "#Budget2026 is a scam, shame on this policy", "Support the #Budget2026 reforms, brilliant"],
 "#CricketFever": ["What a win! #CricketFever best match ever", "Thrilled by #CricketFever tonight, awesome", "Terrible bowling, #CricketFever is a fail"],
 "#AIforAll": ["#AIforAll is incredible, so excited", "Nervous about #AIforAll and job risk", "Thanks for the #AIforAll workshop, great session"]}
BIOS = ["22 y/o college student | cricket", "Software engineer | security & tech", "Journalist covering politics", "Retired professor, health advocate",
        "Founder | fintech startup", "Doctor | health", "28 yrs | developer | AI", "Manager at a bank | finance", "student | sports fan", "प्रोफेसर | राजनीति"]
CITIES = ["Delhi", "Mumbai", "Bhopal", "Bengaluru", "Kolkata", "Chennai", "London", "Dubai"]

@app.post("/api/seed")
def seed(n: int = 700):
    """Synthetic DEMO data only (clearly not real platform data)."""
    rnd = random.Random(42)
    users = [f"user_{i:02d}" for i in range(40)]
    prof = {u: (rnd.choice(BIOS), rnd.choice(CITIES), rnd.choice(["X", "Telegram"])) for u in users}
    hubs, tags, t0, items = users[:5], list(TOPICS), now() - timedelta(days=7), []
    for _ in range(max(1, min(n, 5000))):
        age = rnd.random()
        ts = t0 + timedelta(days=7 * (age ** 0.7))
        recent = (now() - ts) < timedelta(days=2)
        tag = rnd.choices(tags, weights=[6 if recent else 1, 2, 2, 2, 2])[0]
        a = rnd.choice(users)
        r = rnd.choice(hubs) if rnd.random() < 0.6 else rnd.choice(users)
        if r == a: r = None
        text = rnd.choice(TOPICS[tag]) + (f" @{r}" if r and rnd.random() < .4 else "")
        b, c, pl = prof[a]
        items.append({"platform": pl, "author": a, "bio": b, "location": c, "text": text, "ts": ts.isoformat(), "reply_to": r})
    return {"ingested": add_posts(items), "note": "synthetic demo data"}

@app.get("/api/sentiment")
def sentiment():
    ps = allposts()
    days, emo = defaultdict(list), Counter()
    for p in ps:
        days[p["ts"][:10]].append(p["score"]); emo[p["emotion"]] += 1
    tl = [{"day": d, "avg": round(sum(v) / len(v), 3), "count": len(v)} for d, v in sorted(days.items())]
    return {"total": len(ps), "avg": round(sum(p["score"] for p in ps) / len(ps), 3) if ps else 0, "timeline": tl, "emotions": dict(emo)}

def bracket(bio):
    b = bio.lower()
    m = re.search(r"\b(\d{2})\s?(?:y/?o|yrs?|years?)\b", b) or re.search(r"age[: ]+(\d{2})", b)
    if m:
        a = int(m.group(1)); return "<18" if a < 18 else "18-24" if a < 25 else "25-34" if a < 35 else "35-54" if a < 55 else "55+"
    for k, v in (("student", "18-24"), ("college", "18-24"), ("engineer", "25-34"), ("developer", "25-34"), ("founder", "25-34"),
                 ("manager", "35-54"), ("journalist", "25-34"), ("doctor", "35-54"), ("retired", "55+"), ("professor", "35-54")):
        if k in b: return v
    return "unknown"

INT = {"tech": "engineer developer software ai security", "politics": "politic journalist राजनीति", "finance": "fintech bank finance founder",
       "sports": "cricket sport", "health": "health doctor"}

@app.get("/api/demographics")
def demographics():
    users = {}
    for p in allposts(): users[p["author"]] = p
    age, loc, lang, intr = Counter(), Counter(), Counter(), Counter()
    for p in users.values():
        age[bracket(p["bio"])] += 1
        loc[(p["location"] or "unknown").strip() or "unknown"] += 1
        lang["hi" if re.search("[\u0900-\u097F]", p["bio"] + p["text"]) else "ar" if re.search("[\u0600-\u06FF]", p["text"]) else "en"] += 1
        bl = p["bio"].lower()
        for k, ws in INT.items():
            if any(w in bl for w in ws.split()): intr[k] += 1
    return {"users": len(users), "age": dict(age), "location": dict(loc), "language": dict(lang), "interests": dict(intr),
            "note": "Aggregate heuristic inference from public bio/location only."}

@app.get("/api/trends")
def trends(window_hours: int = 24, top: int = 10):
    ps = allposts()
    if not ps: return []
    tmax, w = max(pdt(p["ts"]) for p in ps), timedelta(hours=window_hours)
    rec, prev = Counter(), Counter()
    for p in ps:
        t = pdt(p["ts"])
        for tag in set(x.lower() for x in re.findall(r"#\w+", p["text"])):
            if t > tmax - w: rec[tag] += 1
            elif t > tmax - 2 * w: prev[tag] += 1
    out = []
    for tag in set(rec) | set(prev):
        r, pv = rec[tag], prev[tag]; vel = (r + 1) / (pv + 1)
        out.append({"tag": tag, "recent": r, "previous": pv, "velocity": round(vel, 2), "score": round(r * vel, 2),
                    "projected_next": max(0, 2 * r - pv), "rising": vel > 1.3})
    return sorted(out, key=lambda x: -x["score"])[:top]

@app.get("/api/network")
def network(tag: Optional[str] = None, limit: int = 30):
    ps = allposts(); G = nx.DiGraph()
    for p in ps:
        tg = set([p["reply_to"]] if p["reply_to"] else []) | set(re.findall(r"@(\w+)", p["text"]))
        for t in tg:
            if t != p["author"]:
                w = G.get_edge_data(p["author"], t, {"weight": 0})["weight"]; G.add_edge(p["author"], t, weight=w + 1)
    if not G.number_of_nodes(): return {"nodes": [], "edges": [], "spread": [], "tag": tag}
    pr = nx.pagerank(G, weight="weight")
    keep = {n for n, _ in sorted(pr.items(), key=lambda x: -x[1])[:limit]}
    if not tag:
        tr = trends(top=1); tag = tr[0]["tag"] if tr else None
    first = {}
    for p in ps:
        if tag and tag in p["text"].lower():
            t = pdt(p["ts"]); first[p["author"]] = min(first.get(p["author"], t), t)
    spread = []
    for a, t, _ in G.edges(data=True):
        if a in first and t in first and first[t] < first[a]:
            spread.append({"source": t, "target": a, "tag": tag, "lag_hours": round((first[a] - first[t]).total_seconds() / 3600, 1)})
    spread = sorted(spread, key=lambda x: x["lag_hours"])[:15]
    return {"tag": tag, "nodes": [{"id": n, "rank": round(pr[n], 4), "degree": G.degree(n)} for n in keep],
            "edges": [{"source": a, "target": b, "weight": d["weight"]} for a, b, d in G.edges(data=True) if a in keep and b in keep],
            "spread": spread}

init()
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
