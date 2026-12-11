"""SQLite storage: tasks, change history, notification log and processed inbox files."""
from __future__ import annotations
import hashlib
import json
import sqlite3
from datetime import date, datetime

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL, description TEXT, assignee TEXT, deadline TEXT,
    category TEXT, priority TEXT, score INTEGER, reason TEXT, rubric_priority TEXT,
    status TEXT DEFAULT 'Pending', source TEXT, steps TEXT, flags TEXT,
    engine TEXT, dedupe_key TEXT UNIQUE,
    created_at TEXT, updated_at TEXT, completed_at TEXT
);
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, field TEXT, old_value TEXT, new_value TEXT,
    changed_at TEXT, changed_by TEXT
);
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, kind TEXT, day TEXT, recipient TEXT,
    message TEXT, channels TEXT, created_at TEXT, UNIQUE(task_id, kind, day)
);
CREATE TABLE IF NOT EXISTS processed_files (
    hash TEXT PRIMARY KEY, name TEXT, processed_at TEXT, tasks_added INTEGER
);
"""


def connect(path=None) -> sqlite3.Connection:
    path = path or config.DB_PATH
    path = str(path)
    if path != ":memory:":
        import os
        os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def dedupe_key(t: dict) -> str:
    raw = f"{(t.get('title') or '').lower().strip()}|{(t.get('assignee') or '').lower()}"
    return hashlib.sha1(raw.encode()).hexdigest()


def add_tasks(conn, tasks: list[dict], engine: str = "manual") -> dict:
    """Insert tasks; skip ones already stored (same title + assignee). Returns counts and the new ids."""
    added, skipped = [], []
    for t in tasks:
        key = dedupe_key(t)
        if conn.execute("SELECT 1 FROM tasks WHERE dedupe_key=?", (key,)).fetchone():
            skipped.append(t["title"])
            continue
        now = _now()
        cur = conn.execute(
            "INSERT INTO tasks (title,description,assignee,deadline,category,priority,score,reason,rubric_priority,status,source,steps,flags,engine,dedupe_key,created_at,updated_at,completed_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (t["title"], t.get("description"), t.get("assignee"), t.get("deadline"), t.get("category"), t.get("priority"),
             t.get("score"), t.get("reason"), t.get("rubric_priority"), t.get("status", "Pending"), t.get("source"),
             json.dumps(t.get("steps") or []), json.dumps(t.get("flags") or []), engine, key, now, now,
             now if t.get("status") == "Done" else None))
        tid = cur.lastrowid
        conn.execute("INSERT INTO history (task_id,field,old_value,new_value,changed_at,changed_by) VALUES (?,?,?,?,?,?)",
                     (tid, "created", None, t.get("status", "Pending"), now, engine))
        added.append(tid)
    conn.commit()
    return {"added": added, "skipped": skipped}


def row_to_task(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["steps"] = json.loads(d["steps"] or "[]")
    d["flags"] = json.loads(d["flags"] or "[]")
    return d


def list_tasks(conn, status: str | None = None, assignee: str | None = None) -> list[dict]:
    q, args = "SELECT * FROM tasks WHERE 1=1", []
    if status:
        q += " AND status=?"
        args.append(status)
    if assignee:
        q += " AND assignee=?"
        args.append(assignee)
    q += " ORDER BY CASE priority WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END, COALESCE(deadline,'9999-12-31'), id"
    return [row_to_task(r) for r in conn.execute(q, args)]


def update_task(conn, task_id: int, changed_by: str = "user", **fields) -> bool:
    allowed = {"title", "assignee", "deadline", "priority", "status", "category", "description"}
    row = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
    if not row:
        return False
    now, changed = _now(), False
    for k, v in fields.items():
        if k not in allowed:
            continue
        v = v if v not in ("", None) else None
        if row[k] == v:
            continue
        conn.execute(f"UPDATE tasks SET {k}=?, updated_at=? WHERE id=?", (v, now, task_id))
        conn.execute("INSERT INTO history (task_id,field,old_value,new_value,changed_at,changed_by) VALUES (?,?,?,?,?,?)",
                     (task_id, k, row[k], v, now, changed_by))
        if k == "status":
            conn.execute("UPDATE tasks SET completed_at=? WHERE id=?", (now if v == "Done" else None, task_id))
        changed = True
    conn.commit()
    return changed


def history(conn, limit: int = 100) -> list[dict]:
    q = ("SELECT h.changed_at, h.task_id, t.title, h.field, h.old_value, h.new_value, h.changed_by FROM history h "
         "LEFT JOIN tasks t ON t.id=h.task_id ORDER BY h.id DESC LIMIT ?")
    return [dict(r) for r in conn.execute(q, (limit,))]


def notifications(conn, limit: int = 100) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM notifications ORDER BY id DESC LIMIT ?", (limit,))]


def mark_file_processed(conn, content_hash: str, name: str, n: int):
    conn.execute("INSERT OR REPLACE INTO processed_files VALUES (?,?,?,?)", (content_hash, name, _now(), n))
    conn.commit()


def file_seen(conn, content_hash: str) -> bool:
    return conn.execute("SELECT 1 FROM processed_files WHERE hash=?", (content_hash,)).fetchone() is not None


def summary(conn, today: date) -> dict:
    tasks = list_tasks(conn)
    open_t = [t for t in tasks if t["status"] != "Done"]
    overdue = [t for t in open_t if t["deadline"] and t["deadline"] < today.isoformat()]
    return {
        "total": len(tasks), "pending": sum(t["status"] == "Pending" for t in tasks),
        "in_progress": sum(t["status"] == "In Progress" for t in tasks), "blocked": sum(t["status"] == "Blocked" for t in tasks),
        "done": sum(t["status"] == "Done" for t in tasks), "overdue": len(overdue),
        "unassigned": sum(not t["assignee"] for t in open_t),
        "due_today": sum(t["deadline"] == today.isoformat() for t in open_t),
    }
