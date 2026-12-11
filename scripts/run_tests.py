"""Validation harness: runs the five scenarios through the pipeline and scores the result against the human-labelled answer key.

  python -m scripts.run_tests                                   # offline rules engine
  python -m scripts.run_tests --engine ollama --prompt V3       # your local LLM
  python -m scripts.run_tests --engine gemini --prompt V2

Writes results/test_results_<engine>_<prompt>.json and .csv
"""
from __future__ import annotations
import argparse
import csv
import json
from datetime import date

from assistant import config
from assistant.pipeline import run_pipeline

ORDER = {"Low": 0, "Medium": 1, "High": 2}


def blob(t: dict) -> str:
    return " ".join(str(t.get(k) or "") for k in ("title", "description", "source_sentence")).lower()


def match_tasks(expected: list[dict], predicted: list[dict]):
    """Pair every expected task with the first unused predicted task containing all its keywords."""
    used, pairs = set(), []
    for e in expected:
        hit = None
        for i, p in enumerate(predicted):
            if i not in used and all(k in blob(p) for k in e["match"]):
                hit = i
                break
        if hit is not None:
            used.add(hit)
        pairs.append((e, predicted[hit] if hit is not None else None))
    return pairs, used


def score_scenario(gt: dict, result: dict) -> dict:
    exp, pred = gt["tasks"], result["tasks"]
    pairs, used = match_tasks(exp, pred)
    found = [(e, p) for e, p in pairs if p]
    n_found = len(found)
    recall = n_found / len(exp) if exp else 1
    precision = len(used) / len(pred) if pred else 0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0

    def acc(pairs_, fn):
        vals = [fn(e, p) for e, p in pairs_]
        return round(sum(vals) / len(vals), 3) if vals else None

    open_pairs = [(e, p) for e, p in found if e["status"] != "Done"]
    flag_pairs = [(e, p) for e, p in found if e["flags"]]
    flag_hits = sum(all(f in p["flags"] for f in e["flags"]) for e, p in flag_pairs)
    invented = sum(1 for e, p in found if e["assignee"] is None and p["assignee"] is not None)
    unassigned_exp = sum(1 for e, p in found if e["assignee"] is None)
    spurious_flags = sum(1 for e, p in found if "OVERDUE" in p["flags"] and "OVERDUE" not in e["flags"])
    rows = []
    for e, p in pairs:
        rows.append({
            "expected_task": " ".join(e["match"]), "found": bool(p), "pred_title": p["title"] if p else "",
            "assignee_exp": e["assignee"], "assignee_pred": p["assignee"] if p else None,
            "deadline_exp": e["deadline"], "deadline_pred": p["deadline"] if p else None,
            "priority_exp": e["priority"], "priority_pred": p["priority"] if p else None,
            "status_exp": e["status"], "status_pred": p["status"] if p else None,
            "category_exp": e["category"], "category_pred": p["category"] if p else None,
            "flags_exp": ",".join(e["flags"]), "flags_pred": ",".join(p["flags"]) if p else "",
        })
    extras = [p["title"] for i, p in enumerate(pred) if i not in used]
    return {
        "scenario": gt["name"], "focus": gt["focus"], "expected_tasks": len(exp), "predicted_tasks": len(pred),
        "task_recall": round(recall, 3), "task_precision": round(precision, 3), "task_f1": round(f1, 3),
        "assignee_accuracy": acc(found, lambda e, p: e["assignee"] == p["assignee"]),
        "deadline_accuracy": acc(open_pairs, lambda e, p: e["deadline"] == p["deadline"]),
        "priority_accuracy": acc(open_pairs, lambda e, p: e["priority"] == p["priority"]),
        "priority_within_one": acc(open_pairs, lambda e, p: abs(ORDER[e["priority"]] - ORDER[p["priority"]]) <= 1),
        "status_accuracy": acc(found, lambda e, p: e["status"] == p["status"]),
        "category_accuracy": acc(found, lambda e, p: e["category"] == p["category"]),
        "flag_recall": round(flag_hits / len(flag_pairs), 3) if flag_pairs else None,
        "invented_assignees": f"{invented}/{unassigned_exp}", "spurious_overdue": spurious_flags,
        "extra_tasks": extras, "rows": rows,
        "engine_used": result["meta"]["engine_used"], "warnings": result["meta"]["warnings"],
    }


def verdict(s: dict) -> str:
    ok = s["task_f1"] >= 0.8 and (s["flag_recall"] or 1) >= 0.8 and (s["priority_within_one"] or 1) >= 0.8
    return "PASS" if ok else "REVIEW"


def run(engine: str, prompt: str, model: str | None = None, quiet: bool = False) -> dict:
    out = {"engine": engine, "prompt": prompt, "model": model, "scenarios": []}
    for gt_path in sorted((config.ROOT / "data" / "ground_truth").glob("*.json")):
        gt = json.loads(gt_path.read_text())
        text = (config.ROOT / "data" / "sample_inputs" / (gt_path.stem + ".txt")).read_text()
        res = run_pipeline(text, date.fromisoformat(gt["today"]), engine, prompt, source=gt["source"], model=model)
        sc = score_scenario(gt, res)
        sc["file"] = gt_path.stem
        sc["holdout"] = bool(gt.get("holdout"))
        sc["verdict"] = verdict(sc)
        sc["issues"] = res["issues"]
        sc["raw_tasks"] = [{k: t[k] for k in ("id", "title", "assignee", "deadline", "priority", "status", "category", "flags")} for t in res["tasks"]]
        sc["llm_raw"] = res["meta"].get("raw", {})
        out["scenarios"].append(sc)
        if not quiet:
            print(f"{sc['scenario']:<48} F1={sc['task_f1']:.2f} assignee={sc['assignee_accuracy']} deadline={sc['deadline_accuracy']} "
                  f"priority={sc['priority_accuracy']} (±1: {sc['priority_within_one']}) status={sc['status_accuracy']} flags={sc['flag_recall']} -> {sc['verdict']}")
    keys0 = ["task_recall", "task_precision", "task_f1", "assignee_accuracy", "deadline_accuracy", "priority_accuracy", "priority_within_one", "status_accuracy", "category_accuracy", "flag_recall"]
    keys = ["task_recall", "task_precision", "task_f1", "assignee_accuracy", "deadline_accuracy", "priority_accuracy", "priority_within_one",
            "status_accuracy", "category_accuracy", "flag_recall"]
    dev = [s for s in out["scenarios"] if not s["holdout"]]
    hold = [s for s in out["scenarios"] if s["holdout"]]
    out["holdout_overall"] = {k: hold[0][k] for k in keys0} if hold else None
    out["scenarios_dev"] = len(dev)
    out["overall"] = {k: round(sum(s[k] for s in dev if s[k] is not None) / max(1, sum(s[k] is not None for s in dev)), 3) for k in keys}
    return out


def save(out: dict) -> str:
    config.RESULTS_DIR.mkdir(exist_ok=True)
    stem = f"test_results_{out['engine']}_{out['prompt'] if out['engine'] != 'offline' else 'rules'}"
    (config.RESULTS_DIR / f"{stem}.json").write_text(json.dumps(out, indent=2, default=str))
    with open(config.RESULTS_DIR / f"{stem}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["scenario", "expected_task", "found", "pred_title", "assignee_exp", "assignee_pred", "deadline_exp", "deadline_pred",
                    "priority_exp", "priority_pred", "status_exp", "status_pred", "category_exp", "category_pred", "flags_exp", "flags_pred"])
        for s in out["scenarios"]:
            for r in s["rows"]:
                w.writerow([s["scenario"]] + [r[k] for k in list(r.keys())])
    return stem


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default="offline", choices=config.ENGINES)
    ap.add_argument("--prompt", default="V3", choices=config.PROMPT_VERSIONS)
    ap.add_argument("--model", default=None)
    a = ap.parse_args()
    o = run(a.engine, a.prompt, a.model)
    print("OVERALL", o["overall"])
    print("saved", save(o))
