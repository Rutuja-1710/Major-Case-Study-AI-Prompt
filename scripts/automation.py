"""Automation job: record tasks from the inbox folder, apply status updates, send pending-task reminders.

  python -m scripts.automation --once                 # process inbox + send reminders one time
  python -m scripts.automation --watch --interval 60  # keep running, check every 60 seconds
  python -m scripts.automation --once --engine ollama --prompt V3

Drop a .txt/.eml/.md file with an email, chat log or meeting notes into inbox/ and its tasks are recorded.
A file whose name starts with 'update_' is treated as status updates (e.g. "Priya finished the user guide").
"""
from __future__ import annotations
import argparse
import hashlib
import shutil
import time
from datetime import date, datetime

from assistant import config, db, notifier
from assistant.pipeline import run_pipeline
from assistant.status_updater import apply_updates


def log(msg: str):
    config.LOG_DIR.mkdir(exist_ok=True)
    line = f"{datetime.now().isoformat(timespec='seconds')} {msg}"
    print(line)
    with open(config.LOG_DIR / "automation.log", "a", encoding="utf-8") as f:
        f.write(line + "\n")


def process_inbox(conn, today: date, engine: str, prompt: str, model: str | None = None) -> int:
    done_dir = config.INBOX_DIR / "processed"
    done_dir.mkdir(parents=True, exist_ok=True)
    total = 0
    for path in sorted(config.INBOX_DIR.glob("*")):
        if not path.is_file() or path.suffix.lower() not in {".txt", ".eml", ".md"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        h = hashlib.sha1(text.encode()).hexdigest()
        if db.file_seen(conn, h):
            log(f"skip {path.name} (already processed)")
            shutil.move(str(path), done_dir / path.name)
            continue
        if path.name.lower().startswith("update_"):
            res = apply_updates(conn, text, today)
            for a in res["applied"]:
                log(f"STATUS #{a['task_id']} '{a['title']}': {a['old']} -> {a['new']}  (from: {a['message'][:60]})")
            for u in res["unmatched"]:
                log(f"UNMATCHED update line: {u[:80]}")
            n = len(res["applied"])
        else:
            result = run_pipeline(text, today, engine, prompt, model=model)
            r = db.add_tasks(conn, result["tasks"], engine=result["meta"]["engine_used"])
            for w in result["meta"]["warnings"]:
                log(f"WARNING {w}")
            log(f"RECORDED {len(r['added'])} new task(s) from {path.name} ({len(r['skipped'])} duplicates skipped) using {result['meta']['engine_used']}")
            n = len(r["added"])
        db.mark_file_processed(conn, h, path.name, n)
        shutil.move(str(path), done_dir / path.name)
        total += n
    return total


def run_once(conn, today: date, engine: str, prompt: str, model: str | None = None):
    process_inbox(conn, today, engine, prompt, model)
    sent = notifier.run_reminders(conn, today)
    s = db.summary(conn, today)
    log(f"REMINDERS sent={len(sent)} | open: pending={s['pending']} in_progress={s['in_progress']} blocked={s['blocked']} overdue={s['overdue']} done={s['done']}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--watch", action="store_true")
    ap.add_argument("--interval", type=int, default=60)
    ap.add_argument("--engine", default="offline", choices=config.ENGINES)
    ap.add_argument("--prompt", default="V3", choices=config.PROMPT_VERSIONS)
    ap.add_argument("--model", default=None)
    ap.add_argument("--today", default=None, help="override today's date (YYYY-MM-DD) for demos and tests")
    ap.add_argument("--db", default=None)
    a = ap.parse_args()
    conn = db.connect(a.db)
    if a.watch:
        log(f"watching {config.INBOX_DIR} every {a.interval}s (engine={a.engine}) - Ctrl+C to stop")
        while True:
            run_once(conn, date.fromisoformat(a.today) if a.today else date.today(), a.engine, a.prompt, a.model)
            time.sleep(a.interval)
    else:
        run_once(conn, date.fromisoformat(a.today) if a.today else date.today(), a.engine, a.prompt, a.model)


if __name__ == "__main__":
    main()
