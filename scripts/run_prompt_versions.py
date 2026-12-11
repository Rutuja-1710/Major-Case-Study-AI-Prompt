"""Run prompt versions V1, V2 and V3 on the same scenarios with a real LLM and compare them.

  python -m scripts.run_prompt_versions --engine ollama
  python -m scripts.run_prompt_versions --engine gemini --model gemini-flash-latest

Saves results/test_results_<engine>_V1|V2|V3.json (scores + the raw model output of every stage) and
results/prompt_versions_<engine>.md (a readable comparison you can paste into the report).
Free-tier note: V2/V3 use 4-5 calls per scenario, so a full run is about 40 calls. Gemini free tier allows only a few
requests per minute; the client waits and retries automatically.
"""
from __future__ import annotations
import argparse
import json

from assistant import config
from scripts.run_tests import run, save


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", required=True, choices=["ollama", "gemini", "groq"])
    ap.add_argument("--model", default=None)
    a = ap.parse_args()
    md = [f"# Prompt versions compared - engine: {a.engine}\n", "| Version | Task F1 | Assignee | Deadline | Priority | Priority ±1 | Status | Flags |", "|---|---|---|---|---|---|---|---|"]
    detail = []
    for v in config.PROMPT_VERSIONS:
        print(f"=== {v}")
        o = run(a.engine, v, a.model)
        save(o)
        ov = o["overall"]
        md.append(f"| {v} | {ov['task_f1']} | {ov['assignee_accuracy']} | {ov['deadline_accuracy']} | {ov['priority_accuracy']} | {ov['priority_within_one']} | {ov['status_accuracy']} | {ov['flag_recall']} |")
        s1 = o["scenarios"][1]
        detail.append(f"\n## {v} - generated output for {s1['scenario']}\n```json\n{json.dumps(s1['raw_tasks'], indent=2)}\n```")
    (config.RESULTS_DIR / f"prompt_versions_{a.engine}.md").write_text("\n".join(md + detail), encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
