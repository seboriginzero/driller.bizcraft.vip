#!/usr/bin/env python3
"""Zero-dependency SMTP contact API for driller.bizcraft.vip (reads .env via systemd EnvironmentFile)."""
import json
import os
import re
import smtplib
import ssl
import threading
import time
import urllib.request
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "3092"))
SMTP_HOST = os.getenv("SMTP_HOST", "glcv3.hostico.ro")
SMTP_PORT = int(os.getenv("SMTP_PORT", "465"))
SMTP_USER = os.getenv("SMTP_USER", "hello@bizcraft.vip")
SMTP_PASS = os.getenv("SMTP_PASS", "")
TO_EMAIL = os.getenv("CONTACT_TO_EMAIL", SMTP_USER)
FROM_EMAIL = os.getenv("CONTACT_FROM_EMAIL", SMTP_USER)
MAX_BODY = 32768
TOPICS = {"Booking / Live Show", "Film / Casting", "Music / Feature", "Press / General"}
STATS_TTL = 1800
STATS_LOCK = threading.Lock()
STATS_CACHE = {
    "ts": 0.0,
    "data": {
        "ok": True,
        "tiktok_followers": None,
        "tiktok_likes": None,
        "youtube_subscribers": None,
        "updated_at": None,
    },
}
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"


def fmt_compact(n: int) -> str:
    if n >= 1_000_000:
        v = f"{n / 1_000_000:.1f}".rstrip("0").rstrip(".")
        return f"{v}M"
    if n >= 1_000:
        v = f"{n / 1_000:.1f}".rstrip("0").rstrip(".")
        return f"{v}K"
    return str(n)


def _fetch_html(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return r.read().decode("utf-8", "ignore")


def get_live_stats() -> dict:
    now = time.time()
    with STATS_LOCK:
        if now - STATS_CACHE["ts"] < STATS_TTL and STATS_CACHE["data"]["updated_at"]:
            return dict(STATS_CACHE["data"])

    cur = dict(STATS_CACHE["data"])
    updated = False
    try:
        tt = _fetch_html("https://www.tiktok.com/@driller1371")
        m_f = re.search(r'"followerCount":(\d+)', tt)
        m_h = re.search(r'"heartCount":(\d+)', tt)
        if m_f:
            cur["tiktok_followers"] = fmt_compact(int(m_f.group(1)))
            updated = True
        if m_h:
            cur["tiktok_likes"] = fmt_compact(int(m_h.group(1)))
            updated = True
    except Exception:
        pass

    try:
        yt = _fetch_html("https://www.youtube.com/@driller1371")
        m_y = re.search(r'"content":"([0-9.,]+[KMB]?)\s+subscribers"', yt, re.I)
        if not m_y:
            m_y = re.search(r'"subscriberCountText":\{"simpleText":"([0-9.,]+[KMB]?)\s+subscribers"', yt, re.I)
        if m_y:
            cur["youtube_subscribers"] = m_y.group(1)
            updated = True
    except Exception:
        pass

    if updated:
        cur["updated_at"] = int(now)
    with STATS_LOCK:
        STATS_CACHE["ts"] = now
        STATS_CACHE["data"] = cur
        return dict(cur)


def clean(val: str, limit: int = 120) -> str:
    return " ".join(str(val or "").replace("\r", " ").replace("\n", " ").split())[:limit]


def valid_email(v: str) -> bool:
    parts = v.split("@")
    return len(parts) == 2 and bool(parts[0]) and "." in parts[1] and " " not in v and len(v) <= 254


def send_mail(subject: str, body: str, reply_to: str) -> None:
    domain = FROM_EMAIL.split("@", 1)[1] if "@" in FROM_EMAIL else "bizcraft.vip"
    msg = EmailMessage()
    msg["From"] = formataddr(("DRILLER Hub", FROM_EMAIL))
    msg["To"] = clean(TO_EMAIL, 254)
    msg["Subject"] = clean(subject, 120)
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=domain)
    if valid_email(reply_to):
        msg["Reply-To"] = clean(reply_to, 254)
    msg.set_content(body)
    ctx = ssl.create_default_context()
    with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=15, context=ctx) as s:
        s.login(SMTP_USER, SMTP_PASS)
        s.send_message(msg)


class Handler(BaseHTTPRequestHandler):
    def _json(self, code: int, payload: dict, head: bool = False, cache_control: str = "no-store"):
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", cache_control)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        if not head:
            self.wfile.write(raw)

    def do_HEAD(self):
        if self.path == "/api/health":
            self._json(200, {"ok": True, "service": "driller-bizcraft-vip"}, head=True)
            return
        if self.path == "/api/stats":
            self._json(200, get_live_stats(), head=True, cache_control="public, max-age=900")
            return
        self._json(404, {"ok": False}, head=True)

    def do_GET(self):
        if self.path == "/api/health":
            self._json(200, {"ok": True, "service": "driller-bizcraft-vip"})
            return
        if self.path == "/api/stats":
            self._json(200, get_live_stats(), cache_control="public, max-age=900")
            return
        self._json(404, {"ok": False})

    def do_POST(self):
        if self.path != "/api/contact":
            self._json(404, {"ok": False})
            return
        try:
            clen = int(self.headers.get("Content-Length", "0"))
            if clen <= 0 or clen > MAX_BODY:
                self._json(413 if clen > MAX_BODY else 400, {"ok": False, "error": "Invalid request size."})
                return
            data = json.loads(self.rfile.read(clen).decode("utf-8", "replace"))
            if str(data.get("website", "")).strip():
                self._json(200, {"ok": True})
                return
            name = clean(data.get("name", ""), 80)
            email = clean(data.get("email", ""), 254)
            topic = data.get("topic", "Press / General")
            if topic not in TOPICS:
                topic = "Press / General"
            message = str(data.get("message", "")).strip()[:3000]
            if not name or not valid_email(email) or len(message) < 10:
                self._json(400, {"ok": False, "error": "Please enter your name, a valid email address, and a message of at least 10 characters."})
                return
            body = f"New message from driller.bizcraft.vip\n\nName: {name}\nEmail: {email}\nInquiry: {topic}\n\nMessage:\n{message}"
            send_mail(f"[DRILLER] {topic}: {name}", body, email)
            self._json(200, {"ok": True})
        except Exception as exc:
            self.log_error("POST /api/contact failed: %s", exc)
            self._json(500, {"ok": False, "error": "Could not send message right now. Please try again shortly."})

    def log_message(self, fmt, *args):
        print(f"[driller-api] {self.address_string()} - {fmt % args}", flush=True)


if __name__ == "__main__":
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
