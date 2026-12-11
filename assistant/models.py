"""Task dictionary helpers and label normalisation (used for both rule and LLM output)."""
from __future__ import annotations
import re
from datetime import date
from .config import CATEGORIES, PRIORITIES, STATUSES

NULL_WORDS = {"", "null", "none", "n/a", "na", "unassigned", "unknown", "not specified", "unspecified",
              "tbd", "-", "nobody", "no one", "someone", "somebody", "anyone", "team", "the team", "everyone", "we", "all"}


def new_task(**kw) -> dict:
    t = {
        "id": "", "title": "", "description": "", "assignee": None, "deadline": None, "deadline_text": None,
        "category": "General", "priority": "Medium", "score": None, "reason": "", "rubric_priority": None,
        "status": "Pending", "source": "text", "steps": [], "flags": [], "source_sentence": "",
    }
    t.update(kw)
    return t


def clean_assignee(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, (list, tuple)):
        v = ", ".join(str(x) for x in v if x)
    s = str(v).strip().strip("@").strip()
    if s.lower() in NULL_WORDS:
        return None
    return s


def norm_category(v) -> str:
    s = str(v or "").strip().lower()
    for c in CATEGORIES:
        if s == c.lower() or s.split("/")[0] == c.lower().split("/")[0]:
            return c
    aliases = {"dev": "Development", "coding": "Development", "engineering": "Development", "qa": "Testing/QA",
               "testing": "Testing/QA", "docs": "Documentation", "communication": "Meeting/Communication",
               "meeting": "Meeting/Communication", "finance": "Finance/Admin", "admin": "Finance/Admin",
               "research": "Research/Planning", "planning": "Research/Planning"}
    for k, c in aliases.items():
        if k in s:
            return c
    return "General"


def norm_priority(v) -> str | None:
    s = str(v or "").strip().lower()
    for p in PRIORITIES:
        if s.startswith(p.lower()):
            return p
    if s in {"urgent", "critical", "p0", "p1", "1"}:
        return "High"
    if s in {"normal", "med", "p2", "2"}:
        return "Medium"
    if s in {"p3", "3", "minor"}:
        return "Low"
    return None


def norm_status(v) -> str:
    s = re.sub(r"[\s_-]+", " ", str(v or "").strip().lower())
    if s in {"done", "complete", "completed", "finished", "closed", "resolved"}:
        return "Done"
    if s in {"in progress", "ongoing", "started", "working", "wip", "doing"}:
        return "In Progress"
    if s in {"blocked", "on hold", "stuck", "waiting"}:
        return "Blocked"
    return "Pending"


def iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def to_date(v) -> date | None:
    if v in (None, "", "NaT"):
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None
