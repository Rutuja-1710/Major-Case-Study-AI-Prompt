"""Action-plan builder: groups tasks by time horizon and orders them by priority."""
from __future__ import annotations
from datetime import date, timedelta

from .models import to_date

PRIO_ORDER = {"High": 0, "Medium": 1, "Low": 2}
STEP_TEMPLATES = {
    "Development": ["Clarify the requirement or reproduce the issue", "Implement the change", "Test it locally", "Get it reviewed and deploy"],
    "Design": ["Collect requirements and references", "Create a first draft or wireframe", "Review it with the requester", "Finalise and hand over"],
    "Testing/QA": ["Prepare test cases or a checklist", "Run the tests and log defects", "Re-test fixes and report results"],
    "Documentation": ["Gather the inputs", "Write the first draft", "Review and correct it", "Share it with the team"],
    "Meeting/Communication": ["Prepare the message or agenda", "Confirm time and recipients", "Send it or hold the meeting", "Record outcomes and follow-ups"],
    "Finance/Admin": ["Collect the details and approvals", "Prepare the document or payment", "Submit and keep the confirmation", "File the record"],
    "Research/Planning": ["Define the question", "Gather data or options", "Compare and summarise", "Share the recommendation"],
    "General": ["Clarify what done looks like", "Do the work", "Confirm completion with the requester"],
}
GROUPS = ["Overdue", "Today", "Tomorrow", "This week", "Later", "No deadline"]


def default_steps(category: str) -> list[str]:
    return list(STEP_TEMPLATES.get(category, STEP_TEMPLATES["General"]))


def group_of(deadline, today: date) -> str:
    d = to_date(deadline)
    if d is None:
        return "No deadline"
    if d < today:
        return "Overdue"
    if d == today:
        return "Today"
    if d == today + timedelta(days=1):
        return "Tomorrow"
    end_of_week = today + timedelta(days=6 - today.weekday())
    return "This week" if d <= end_of_week else "Later"


def sort_key(t: dict):
    d = to_date(t.get("deadline")) or date.max
    return (PRIO_ORDER.get(t.get("priority"), 1), d, -(t.get("score") or 0))


def build_plan(tasks: list[dict], today: date, issues: list[str] | None = None) -> dict:
    open_tasks = [t for t in tasks if t.get("status") != "Done"]
    ordered = sorted(open_tasks, key=sort_key)
    groups: dict[str, list[dict]] = {g: [] for g in GROUPS}
    for rank, t in enumerate(ordered, 1):
        groups[group_of(t.get("deadline"), today)].append({
            "order": rank, "id": t.get("id"), "title": t["title"], "assignee": t.get("assignee") or "UNASSIGNED",
            "deadline": t.get("deadline"), "priority": t.get("priority"),
            "steps": t.get("steps") or default_steps(t.get("category", "General")),
        })
    return {"today": today.isoformat(), "order": [t.get("id") for t in ordered],
            "groups": {k: v for k, v in groups.items() if v},
            "done": [t["title"] for t in tasks if t.get("status") == "Done"],
            "risks": list(issues or [])}
