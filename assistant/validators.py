"""Output validation: duplicate merging and flags for incomplete / conflicting information."""
from __future__ import annotations
import re
from collections import defaultdict
from datetime import date
from difflib import SequenceMatcher

from .models import to_date

FLAG_TEXT = {
    "UNASSIGNED": "No responsible person stated",
    "NO_DEADLINE": "No deadline stated",
    "OVERDUE": "Deadline already passed",
    "DEADLINE_CONFLICT": "Conflicting deadlines mentioned for this task",
    "WORKLOAD_CLASH": "Same person has several tasks due on the same day",
    "PRIORITY_MISMATCH": "AI priority differs from the rubric priority",
}


def _tokens(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", s.lower()) if len(w) > 2 and w not in {"the", "and", "for", "with", "that", "this"}}


def similar(a: str, b: str) -> bool:
    ra = SequenceMatcher(None, a.lower(), b.lower()).ratio()
    ta, tb = _tokens(a), _tokens(b)
    jac = len(ta & tb) / max(1, len(ta | tb))
    contain = len(ta & tb) / max(1, min(len(ta), len(tb))) if min(len(ta), len(tb)) >= 3 else 0
    return ra >= 0.75 or jac >= 0.6 or contain >= 0.8


def merge_duplicates(tasks: list[dict]) -> list[dict]:
    """Merge repeated mentions of the same task; flag it if the deadlines disagree."""
    out: list[dict] = []
    for t in tasks:
        match = None
        for o in out:
            same_person = (o["assignee"] == t["assignee"]) or o["assignee"] is None or t["assignee"] is None
            if same_person and similar(o["title"], t["title"]):
                match = o
                break
        if not match:
            out.append(t)
            continue
        d1, d2 = to_date(match["deadline"]), to_date(t["deadline"])
        if d1 and d2 and d1 != d2:
            match["deadline"] = min(d1, d2).isoformat()
            match["deadline_text"] = f"{match.get('deadline_text')} / {t.get('deadline_text')}"
            if "DEADLINE_CONFLICT" not in match["flags"]:
                match["flags"].append("DEADLINE_CONFLICT")
        elif d2 and not d1:
            match["deadline"], match["deadline_text"] = t["deadline"], t["deadline_text"]
        if not match["assignee"] and t["assignee"]:
            match["assignee"] = t["assignee"]
        if t["status"] == "Done" or (t["status"] == "In Progress" and match["status"] == "Pending"):
            match["status"] = t["status"]
        match["description"] = (match["description"] + " | " + t["description"]).strip(" |")
    for i, t in enumerate(out, 1):
        t["id"] = f"T{i}"
    return out


def validate(tasks: list[dict], today: date) -> list[str]:
    """Add flag codes to each task and return human-readable plan-level issues."""
    issues: list[str] = []
    for t in tasks:
        flags = set(t.get("flags") or [])
        flags -= {"UNASSIGNED", "NO_DEADLINE", "OVERDUE", "WORKLOAD_CLASH"}
        d = to_date(t.get("deadline"))
        if t.get("status") == "Done":                       # finished work needs no owner/deadline warnings
            t["flags"] = sorted(flags - {"DEADLINE_CONFLICT"})
            continue
        if not t.get("assignee"):
            flags.add("UNASSIGNED")
        if d is None:
            flags.add("NO_DEADLINE")
        elif d < today:
            flags.add("OVERDUE")
        t["flags"] = sorted(flags)

    by_key: dict[tuple, list[dict]] = defaultdict(list)
    for t in tasks:
        d = to_date(t.get("deadline"))
        if t.get("assignee") and d and t.get("status") != "Done":
            by_key[(t["assignee"], d)].append(t)
    for (who, d), group in by_key.items():
        if len(group) >= 2:
            for t in group:
                t["flags"] = sorted(set(t["flags"]) | {"WORKLOAD_CLASH"})
            issues.append(f"{who} has {len(group)} tasks due on {d.isoformat()}: " + "; ".join(g["title"] for g in group))

    for t in tasks:
        label = t["title"]
        for f in t["flags"]:
            if f == "UNASSIGNED":
                issues.append(f"'{label}' has no responsible person")
            elif f == "NO_DEADLINE":
                issues.append(f"'{label}' has no deadline")
            elif f == "OVERDUE":
                issues.append(f"'{label}' is overdue (was due {t['deadline']})")
            elif f == "DEADLINE_CONFLICT":
                issues.append(f"'{label}' has conflicting deadlines ({t.get('deadline_text')}); earliest used")
            elif f == "PRIORITY_MISMATCH":
                issues.append(f"'{label}': AI priority {t['priority']} vs rubric {t['rubric_priority']}")
    return issues
