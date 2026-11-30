"""Live collectors. Need API credentials in env vars (see README)."""
import json, os, urllib.parse, urllib.request
from datetime import datetime, timezone

def _get(url, headers=None):
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=20) as r:
        return json.load(r)

def telegram_updates():
    tok = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not tok:
        raise RuntimeError("TELEGRAM_BOT_TOKEN not set")
    out = []
    for u in _get(f"https://api.telegram.org/bot{tok}/getUpdates").get("result", []):
        m = u.get("message") or u.get("channel_post")
        if not m or not m.get("text"):
            continue
        f = m.get("from") or m.get("chat") or {}
        rt = ((m.get("reply_to_message") or {}).get("from") or {}).get("username")
        out.append({"platform": "Telegram", "author": f.get("username") or str(f.get("id", "unknown")),
                    "text": m["text"], "ts": datetime.fromtimestamp(m["date"], timezone.utc).isoformat(),
                    "bio": "", "location": "", "reply_to": rt})
    return out

def x_search(query, max_results=50):
    tok = os.environ.get("X_BEARER_TOKEN")
    if not tok:
        raise RuntimeError("X_BEARER_TOKEN not set")
    qs = urllib.parse.urlencode({"query": query, "max_results": max(10, min(max_results, 100)),
        "tweet.fields": "created_at,author_id", "expansions": "author_id", "user.fields": "username,description,location"})
    d = _get("https://api.twitter.com/2/tweets/search/recent?" + qs, {"Authorization": f"Bearer {tok}"})
    users = {u["id"]: u for u in d.get("includes", {}).get("users", [])}
    return [{"platform": "X", "author": users.get(t["author_id"], {}).get("username", t["author_id"]),
             "text": t["text"], "ts": t.get("created_at"), "bio": users.get(t["author_id"], {}).get("description", ""),
             "location": users.get(t["author_id"], {}).get("location", ""), "reply_to": None} for t in d.get("data", [])]
