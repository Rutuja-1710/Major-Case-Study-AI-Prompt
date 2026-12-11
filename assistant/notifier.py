"""Pending-task notifications: overdue, due today, due tomorrow, unassigned.

Always writes to logs/notifications.log and to the notifications table (so there is a stored record);
optionally also sends e-mail (SMTP, e.g. a Gmail app password) and/or a Telegram message. All free.
Each (task, kind, day) is sent only once, so running the reminder job repeatedly never spams people.
"""
from __future__ import annotations
import csv
import json
import smtplib
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from email.message import EmailMessage

from . import config
from .db import _now, list_tasks


def _team_emails() -> dict:
    path = config.ROOT / "data" / "team.csv"
    if not path.exists():
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {r["name"].strip().lower(): r["email"].strip() for r in csv.DictReader(f) if r.get("email")}


def due_notifications(conn, today: date) -> list[dict]:
    out = []
    for t in list_tasks(conn):
        if t["status"] == "Done":
            continue
        who = t["assignee"] or "Team lead"
        d = t["deadline"]
        if d and d < today.isoformat():
            days = (today - date.fromisoformat(d)).days
            kind, msg = "OVERDUE", f"'{t['title']}' is {days} day(s) overdue (was due {d}). Priority: {t['priority']}."
        elif d == today.isoformat():
            kind, msg = "DUE_TODAY", f"'{t['title']}' is due TODAY. Priority: {t['priority']}. Status: {t['status']}."
        elif d == (today + timedelta(days=1)).isoformat():
            kind, msg = "DUE_TOMORROW", f"'{t['title']}' is due tomorrow ({d}). Priority: {t['priority']}. Status: {t['status']}."
        elif not t["assignee"]:
            kind, msg = "UNASSIGNED", f"'{t['title']}' has no owner yet. Please assign it."
        else:
            continue
        out.append({"task_id": t["id"], "kind": kind, "recipient": who, "message": msg})
    return out


def _send_email(to: str, subject: str, body: str):
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = config.SMTP_USER, to, subject
    msg.set_content(body)
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=30) as s:
        s.starttls()
        s.login(config.SMTP_USER, config.SMTP_PASS)
        s.send_message(msg)


def _send_telegram(text: str):
    url = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": config.TELEGRAM_CHAT_ID, "text": text}).encode()
    urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=20).read()


def run_reminders(conn, today: date, console: bool = True) -> list[dict]:
    """Create and send every reminder that has not been sent today. Returns what was sent."""
    config.LOG_DIR.mkdir(exist_ok=True)
    emails = _team_emails()
    sent = []
    for n in due_notifications(conn, today):
        if conn.execute("SELECT 1 FROM notifications WHERE task_id=? AND kind=? AND day=?",
                        (n["task_id"], n["kind"], today.isoformat())).fetchone():
            continue
        channels = ["log"]
        line = f"{datetime.now().isoformat(timespec='seconds')} [{n['kind']}] to {n['recipient']}: {n['message']}"
        with open(config.LOG_DIR / "notifications.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")
        if console:
            print("NOTIFY", line)
            channels.append("console")
        try:
            if config.SMTP_HOST and config.SMTP_USER:
                to = emails.get(n["recipient"].lower(), config.NOTIFY_EMAIL_TO)
                if to:
                    _send_email(to, f"[Task reminder] {n['kind'].replace('_', ' ').title()}", n["message"])
                    channels.append("email")
            if config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID:
                _send_telegram(f"{n['recipient']}: {n['message']}")
                channels.append("telegram")
        except Exception as e:                       # a failing channel must never stop the job
            channels.append(f"error:{type(e).__name__}")
        conn.execute("INSERT INTO notifications (task_id,kind,day,recipient,message,channels,created_at) VALUES (?,?,?,?,?,?,?)",
                     (n["task_id"], n["kind"], today.isoformat(), n["recipient"], n["message"], ",".join(channels), _now()))
        sent.append({**n, "channels": channels})
    conn.commit()
    return sent
