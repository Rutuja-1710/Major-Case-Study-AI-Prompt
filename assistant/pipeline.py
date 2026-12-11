"""Prompt-chaining pipeline: extract -> classify -> prioritise -> plan -> validate.

engine = "offline" uses the rule engine only.
engine = "ollama" | "gemini" | "groq" runs the LLM chain for the chosen prompt version (V1/V2/V3).
If an LLM stage fails (rate limit, Ollama not running, bad JSON), that stage falls back to the
rule engine so the app never stops, and the fallback is recorded in meta["warnings"].
"""
from __future__ import annotations
import json
import time
from datetime import date

from . import rules_engine as rules
from .dates import parse_deadline_text
from .llm import LLMClient, LLMError
from .models import (clean_assignee, iso, new_task, norm_category, norm_priority, norm_status, to_date)
from .planner import build_plan, default_steps
from .prompts import VERSIONS, CATS
from .scoring import score_task
from .validators import merge_duplicates, validate

WEEKDAY = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _tasks_json(tasks: list[dict], today: date, with_iso: bool, fields: tuple) -> str:
    rows = []
    for t in tasks:
        row = {"id": t["id"], "title": t["title"]}
        if "assignee" in fields:
            row["assignee"] = t["assignee"]
        if "deadline" in fields:
            if with_iso:
                row["deadline_iso"] = t["deadline"]
            else:
                row["deadline_text"] = t["deadline_text"]
        if "category" in fields:
            row["category"] = t["category"]
        if "priority" in fields:
            row["priority"] = t["priority"]
        rows.append(row)
    return json.dumps(rows, ensure_ascii=False)


def _by_id(obj, key: str) -> dict:
    """Return {id: item} from {"tasks":[...]} / {"plan":[...]} / a bare list."""
    items = obj.get(key, obj.get("tasks", [])) if isinstance(obj, dict) else obj
    return {str(i.get("id")): i for i in items if isinstance(i, dict) and i.get("id") is not None}


def _pick(d: dict, *keys, default=None):
    for k in keys:
        if k in d and d[k] not in (None, ""):
            return d[k]
    return default


def _task_from_llm(i: int, item: dict, today: date, source: str) -> dict:
    title = str(_pick(item, "title", "task", "description", "name", default="")).strip()
    raw_dl = _pick(item, "deadline_text", "deadline", "due", "due_date", "due_on")
    d = parse_deadline_text(raw_dl, today)
    t = new_task(id=str(_pick(item, "id", default=f"T{i}")), title=title, description=str(_pick(item, "description", default=title)),
                 assignee=clean_assignee(_pick(item, "assignee", "responsible", "owner", "assigned_to", "person")),
                 deadline=iso(d), deadline_text=str(raw_dl) if raw_dl else None, status=norm_status(item.get("status")),
                 source=source, source_sentence=title)
    if _pick(item, "category"):
        t["category"] = norm_category(item["category"])
    p = norm_priority(item.get("priority"))
    if p:
        t["priority"] = p
        t["reason"] = str(_pick(item, "reason", default=""))
    steps = _pick(item, "steps", "subtasks")
    if isinstance(steps, list):
        t["steps"] = [str(x) for x in steps][:6]
    return t


def _llm_extract_chain(client: LLMClient, version: str, text: str, today: date, source: str, meta: dict) -> list[dict]:
    P = VERSIONS[version]
    system = P["system"].format(today=today.isoformat(), weekday=WEEKDAY[today.weekday()]) if P.get("system") else ""

    # 1. extract
    obj, raw = client.complete_json(P["extract"].format(text=text), system)
    meta["raw"]["extract"] = raw
    items = obj.get("tasks", []) if isinstance(obj, dict) else obj
    tasks = [_task_from_llm(i, it, today, source) for i, it in enumerate(items, 1) if isinstance(it, dict)]
    for i, t in enumerate(tasks, 1):
        t["id"] = f"T{i}"
        t["priority"], t["reason"] = "Medium", ""
    meta["stages"].append({"stage": "extract", "engine": client.provider, "ok": True, "count": len(tasks)})

    # 2. classify
    try:
        obj, raw = client.complete_json(P["classify"].format(cats=CATS, tasks_json=_tasks_json(tasks, today, True, ())), system)
        meta["raw"]["classify"] = raw
        m = _by_id(obj, "tasks")
        for t in tasks:
            t["category"] = norm_category(m.get(t["id"], {}).get("category"))
        meta["stages"].append({"stage": "classify", "engine": client.provider, "ok": True})
    except LLMError as e:
        rules.classify(tasks)
        meta["stages"].append({"stage": "classify", "engine": "offline (fallback)", "ok": False, "error": str(e)})
        meta["warnings"].append(f"classify fell back to rules: {e}")

    # 3. prioritise  (V2 only sees the deadline words; V3 gets ISO dates + today + the rubric)
    try:
        with_iso = version == "V3"
        prompt = P["prioritise"].format(today=today.isoformat(), tasks_json=_tasks_json(tasks, today, with_iso, ("deadline",)))
        obj, raw = client.complete_json(prompt, system)
        meta["raw"]["prioritise"] = raw
        m = _by_id(obj, "tasks")
        for t in tasks:
            it = m.get(t["id"], {})
            p = norm_priority(it.get("priority"))
            if p:
                t["priority"], t["reason"] = p, str(it.get("reason", ""))
                if isinstance(it.get("score"), (int, float)):
                    t["score"] = int(it["score"])
        meta["stages"].append({"stage": "prioritise", "engine": client.provider, "ok": True})
    except LLMError as e:
        rules.prioritise(tasks, today)
        meta["stages"].append({"stage": "prioritise", "engine": "offline (fallback)", "ok": False, "error": str(e)})
        meta["warnings"].append(f"prioritise fell back to rules: {e}")

    # 4. plan (steps per task)
    try:
        prompt = P["plan"].format(today=today.isoformat(), tasks_json=_tasks_json(tasks, today, True, ("assignee", "deadline", "category", "priority")))
        obj, raw = client.complete_json(prompt, system)
        meta["raw"]["plan"] = raw
        m = _by_id(obj, "plan")
        for t in tasks:
            steps = m.get(t["id"], {}).get("steps")
            if isinstance(steps, list) and steps:
                t["steps"] = [str(x) for x in steps][:6]
        if isinstance(obj, dict) and isinstance(obj.get("risks"), list):
            meta["llm_risks"] = [str(r) for r in obj["risks"]]
        meta["stages"].append({"stage": "plan", "engine": client.provider, "ok": True})
    except LLMError as e:
        meta["stages"].append({"stage": "plan", "engine": "offline (fallback)", "ok": False, "error": str(e)})
        meta["warnings"].append(f"plan fell back to templates: {e}")

    # 5. optional self-check (V3)
    if P.get("selfcheck"):
        try:
            obj, raw = client.complete_json(P["selfcheck"].format(text=text, tasks_json=_tasks_json(tasks, today, True, ("assignee", "deadline"))), system)
            meta["raw"]["selfcheck"] = raw
            if isinstance(obj, dict) and obj.get("missing"):
                meta["warnings"].append("self-check says possibly missed: " + "; ".join(map(str, obj["missing"]))[:300])
            meta["stages"].append({"stage": "selfcheck", "engine": client.provider, "ok": True})
        except LLMError as e:
            meta["stages"].append({"stage": "selfcheck", "engine": client.provider, "ok": False, "error": str(e)})
    return tasks


def _llm_single(client: LLMClient, text: str, today: date, source: str, meta: dict) -> list[dict]:
    obj, raw = client.complete_json(VERSIONS["V1"]["single"].format(text=text))
    meta["raw"]["single"] = raw
    items = obj.get("tasks", []) if isinstance(obj, dict) else obj
    tasks = [_task_from_llm(i, it, today, source) for i, it in enumerate(items, 1) if isinstance(it, dict)]
    for i, t in enumerate(tasks, 1):
        t["id"] = f"T{i}"
    if isinstance(obj, dict) and obj.get("action_plan") is not None:
        meta["llm_action_plan"] = obj["action_plan"]
    meta["stages"].append({"stage": "single-prompt", "engine": client.provider, "ok": True, "count": len(tasks)})
    return tasks


def run_pipeline(text: str, today: date | None = None, engine: str = "offline", prompt_version: str = "V3",
                 source: str | None = None, model: str | None = None, api_key: str | None = None,
                 allow_fallback: bool = True) -> dict:
    today = today or date.today()
    source = source or rules.detect_source(text)
    t0 = time.time()
    meta = {"engine_requested": engine, "engine_used": engine, "prompt_version": prompt_version if engine != "offline" else "rules",
            "model": None, "today": today.isoformat(), "stages": [], "warnings": [], "raw": {}}
    tasks: list[dict] = []

    if engine == "offline":
        tasks = rules.extract(text, today, source)
        rules.classify(tasks)
        rules.prioritise(tasks, today)
        meta["stages"].append({"stage": "rules (extract+classify+prioritise+plan)", "engine": "offline", "ok": True, "count": len(tasks)})
    else:
        try:
            client = LLMClient(engine, model, api_key)
            meta["model"] = client.model
            if prompt_version == "V1":
                tasks = _llm_single(client, text, today, source, meta)
            else:
                tasks = _llm_extract_chain(client, prompt_version, text, today, source, meta)
        except LLMError as e:
            if not allow_fallback:
                raise
            meta["warnings"].append(f"{engine} unavailable, used offline rules instead: {e}")
            meta["engine_used"] = "offline (fallback)"
            tasks = rules.extract(text, today, source)
            rules.classify(tasks)
            rules.prioritise(tasks, today)
            meta["stages"].append({"stage": "rules fallback", "engine": "offline", "ok": True, "count": len(tasks)})

    # post-processing shared by every engine
    tasks = merge_duplicates(tasks)
    for t in tasks:
        d = to_date(t["deadline"])
        if t["status"] == "Done" and d and d <= today:
            t["deadline"], t["deadline_text"] = None, None
            d = None
        score, label, reason = score_task(f"{t['title']} {t['description']}", d, today)
        t["rubric_priority"] = label
        if meta["engine_used"].startswith("offline"):          # rules engine: re-score after duplicates were merged
            t["score"], t["priority"] = score, label
            t["reason"] = ("already done; " if t["status"] == "Done" else "") + reason
        elif meta["engine_used"] == engine:
            if t.get("score") is None:
                t["score"] = score
            if t["status"] != "Done" and t["priority"] != label:
                t["flags"] = sorted(set(t["flags"]) | {"PRIORITY_MISMATCH"})
            if not t.get("reason"):
                t["reason"] = reason
        if not t["steps"]:
            t["steps"] = default_steps(t["category"])
    issues = validate(tasks, today)
    plan = build_plan(tasks, today, issues)
    meta["seconds"] = round(time.time() - t0, 2)
    return {"tasks": tasks, "plan": plan, "issues": issues, "meta": meta}
