"""Automatic status updates from short messages such as
   "Rahul finished the login fix", "done: invoice to client", "#4 blocked - waiting for vendor".
The message is matched to the most similar open task and its status is changed (with an audit trail)."""
from __future__ import annotations
import re
from datetime import date

from . import rules_engine as rules
from .db import list_tasks, update_task

STOP = {"the", "a", "an", "to", "for", "and", "of", "on", "in", "with", "is", "are", "was", "has", "have", "been", "it", "this", "that", "my", "our",
        "done", "finished", "completed", "complete", "working", "started", "blocked", "waiting", "progress", "task", "update", "status"}
EXPLICIT_DONE = re.compile(r"^\s*(?:done|completed|finished|closed)\s*[:\-]\s*(.+)$", re.I)
EXPLICIT_PROG = re.compile(r"^\s*(?:in progress|started|wip)\s*[:\-]\s*(.+)$", re.I)
EXPLICIT_BLOCK = re.compile(r"^\s*(?:blocked|stuck|on hold)\s*[:\-]\s*(.+)$", re.I)
ID_REF = re.compile(r"(?:task\s*)?#(\d+)", re.I)


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[: -len(suf)]
    return w


def _tokens(s: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in STOP and len(w) > 2}


def _status_of(line: str) -> tuple[str | None, str]:
    for rx, st in ((EXPLICIT_DONE, "Done"), (EXPLICIT_PROG, "In Progress"), (EXPLICIT_BLOCK, "Blocked")):
        m = rx.match(line)
        if m:
            return st, m.group(1)
    st = rules._detect_status(line)
    if st != "Pending":
        return st, line
    if re.search(r"\b(reopen|not done yet|still pending|not started)\b", line, re.I):
        return "Pending", line
    return None, line


def best_match(line: str, tasks: list[dict]) -> tuple[dict | None, float]:
    m = ID_REF.search(line)
    if m:
        for t in tasks:
            if t["id"] == int(m.group(1)):
                return t, 1.0
    lt = _tokens(line)
    best, score = None, 0.0
    for t in tasks:
        tt = _tokens(t["title"])
        if not tt:
            continue
        sc = len(tt & lt) / len(tt)
        if t["assignee"] and t["assignee"].split(",")[0].lower() in line.lower():
            sc += 0.2
        if sc > score:
            best, score = t, sc
    return best, score


def apply_updates(conn, text: str, today: date, threshold: float = 0.5, changed_by: str = "auto-update") -> dict:
    applied, unmatched = [], []
    for sentence, _speaker, _known in rules._units(text):
        status, core = _status_of(sentence)
        if not status:
            continue
        tasks = [t for t in list_tasks(conn) if t["status"] != "Done" or status == "Pending"]
        task, score = best_match(sentence if status else core, tasks)
        if task and score >= threshold:
            if task["status"] != status:
                update_task(conn, task["id"], changed_by=changed_by, status=status)
                applied.append({"task_id": task["id"], "title": task["title"], "old": task["status"], "new": status, "message": sentence, "match": round(score, 2)})
        else:
            unmatched.append(sentence)
    return {"applied": applied, "unmatched": unmatched}
