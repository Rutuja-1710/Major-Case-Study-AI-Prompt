"""AI-Based Daily Task & Priority Management Assistant - Streamlit dashboard.

Run:  streamlit run app.py
"""
from __future__ import annotations
from datetime import date

import pandas as pd
import streamlit as st

from assistant import config, db, notifier
from assistant.llm import LLMClient, LLMError
from assistant.pipeline import run_pipeline
from assistant.planner import GROUPS, build_plan
from assistant.prompts import VERSIONS
from assistant.rules_engine import detect_source
from assistant.status_updater import apply_updates
from assistant.validators import validate

st.set_page_config(page_title="AI Task & Priority Assistant", page_icon="✅", layout="wide")

SAMPLES = {p.stem: p for p in sorted((config.ROOT / "data" / "sample_inputs").glob("*.txt"))}
PRIO_ICON = {"High": "🔴 High", "Medium": "🟠 Medium", "Low": "🟢 Low"}


@st.cache_resource
def get_conn():
    return db.connect()


conn = get_conn()

# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.title("⚙️ Settings")
    today = st.date_input("Reference date (today)", value=date.today(),
                          help="Relative deadlines such as 'by Friday' are resolved from this date. Change it for demos.")
    engine = st.selectbox("AI engine", config.ENGINES, index=0,
                          format_func=lambda e: {"offline": "Offline rules (no AI, always works)", "ollama": "Ollama (local, free)",
                                                 "gemini": "Google Gemini API (free tier)", "groq": "Groq API (free tier)"}[e])
    prompt_version = st.selectbox("Prompt version", config.PROMPT_VERSIONS, index=2,
                                  format_func=lambda v: f"{v} - {VERSIONS[v]['description']}", disabled=engine == "offline")
    default_model = {"ollama": config.OLLAMA_MODEL, "gemini": config.GEMINI_MODEL, "groq": config.GROQ_MODEL}.get(engine, "")
    model = st.text_input("Model", value=default_model, disabled=engine == "offline")
    api_key = st.text_input("API key", type="password", disabled=engine not in ("gemini", "groq"),
                            help="Or set GEMINI_API_KEY / GROQ_API_KEY as an environment variable.")
    if engine != "offline" and st.button("Test AI connection"):
        try:
            c = LLMClient(engine, model or None, api_key or None)
            c.complete_json('Reply with the JSON {"ok": true}')
            st.success(f"{engine} is working ({c.model})")
        except LLMError as e:
            st.error(f"{e}")
    st.caption("If the AI is unreachable or out of free quota, the app automatically falls back to the offline rules, so it never stops.")
    st.divider()
    s = db.summary(conn, today)
    st.metric("Tasks stored", s["total"])
    st.caption(f"Database: {config.DB_PATH.name}")

st.title("✅ AI Task & Priority Management Assistant")
st.caption("Turn emails, chats and meeting notes into categorised, prioritised tasks with an action plan and progress tracking.")

tab_add, tab_dash, tab_plan, tab_status, tab_prompts = st.tabs(
    ["1 · Add tasks", "2 · Dashboard", "3 · Action plan", "4 · Status & alerts", "5 · Prompts & workflow"])

# ------------------------------------------------------------------ 1. add tasks
with tab_add:
    left, right = st.columns([3, 2])
    with left:
        sample = st.selectbox("Load a sample input", ["(type or paste your own)"] + list(SAMPLES))
        default_text = SAMPLES[sample].read_text() if sample in SAMPLES else st.session_state.get("raw_text", "")
        text = st.text_area("Paste an email, chat log or meeting notes", value=default_text, height=300, key=f"text_{sample}")
        src = st.radio("Source type", ["Auto-detect", "email", "chat", "meeting"], horizontal=True)
        if st.button("🔍 Extract tasks", type="primary", disabled=not text.strip()):
            with st.spinner("Running the prompt chain: extract → classify → prioritise → plan"):
                st.session_state["preview"] = run_pipeline(text, today, engine, prompt_version,
                                                           None if src == "Auto-detect" else src, model or None, api_key or None)
    with right:
        with st.expander("➕ Add a task manually", expanded=True):
            with st.form("manual", clear_on_submit=True):
                m_title = st.text_input("Task description")
                c1, c2 = st.columns(2)
                m_who = c1.text_input("Responsible person")
                m_prio = c2.selectbox("Priority", config.PRIORITIES, index=1)
                m_has_dl = c1.checkbox("Has a deadline", value=True)
                m_dl = c2.date_input("Deadline", value=date.today())
                m_status = c1.selectbox("Status", config.STATUSES)
                m_cat = c2.selectbox("Category", config.CATEGORIES, index=len(config.CATEGORIES) - 1)
                if st.form_submit_button("Save task") and m_title.strip():
                    r = db.add_tasks(conn, [{"title": m_title.strip(), "description": m_title.strip(), "assignee": m_who.strip() or None,
                                             "deadline": m_dl.isoformat() if m_has_dl else None, "priority": m_prio, "status": m_status,
                                             "category": m_cat, "source": "manual", "steps": [], "flags": []}], engine="manual")
                    st.success("Saved." if r["added"] else "A task with the same title and owner already exists.")

    prev = st.session_state.get("preview")
    if prev:
        meta = prev["meta"]
        st.subheader("Extracted tasks (edit anything before saving)")
        st.caption(f"Engine used: **{meta['engine_used']}** · prompt: **{meta['prompt_version']}** · {len(prev['tasks'])} tasks · {meta['seconds']}s")
        for w in meta["warnings"]:
            st.warning(w)
        df = pd.DataFrame([{
            "Save": True, "Title": t["title"], "Assignee": t["assignee"], "Deadline": pd.to_datetime(t["deadline"]).date() if t["deadline"] else None,
            "Priority": t["priority"], "Status": t["status"], "Category": t["category"], "Why": t["reason"], "Flags": ", ".join(t["flags"]),
        } for t in prev["tasks"]])
        edited = st.data_editor(df, hide_index=True, use_container_width=True, key="preview_editor", column_config={
            "Priority": st.column_config.SelectboxColumn(options=config.PRIORITIES), "Status": st.column_config.SelectboxColumn(options=config.STATUSES),
            "Category": st.column_config.SelectboxColumn(options=config.CATEGORIES), "Deadline": st.column_config.DateColumn(format="YYYY-MM-DD"),
            "Why": st.column_config.TextColumn(disabled=True), "Flags": st.column_config.TextColumn(disabled=True)})
        if prev["issues"]:
            with st.expander(f"⚠️ {len(prev['issues'])} issue(s) found by the validator"):
                for i in prev["issues"]:
                    st.write("• " + i)
        if st.button("💾 Save selected tasks to the database"):
            rows = []
            for (_, e), t in zip(edited.iterrows(), prev["tasks"]):
                if not e["Save"]:
                    continue
                t = dict(t)
                t.update(title=e["Title"], assignee=(e["Assignee"] or None) if pd.notna(e["Assignee"]) else None,
                         deadline=e["Deadline"].isoformat() if pd.notna(e["Deadline"]) and e["Deadline"] else None,
                         priority=e["Priority"], status=e["Status"], category=e["Category"])
                rows.append(t)
            r = db.add_tasks(conn, rows, engine=meta["engine_used"])
            st.success(f"Saved {len(r['added'])} task(s). Skipped {len(r['skipped'])} duplicate(s).")
            st.session_state.pop("preview")
            st.rerun()

# ------------------------------------------------------------------ 2. dashboard
with tab_dash:
    s = db.summary(conn, today)
    cols = st.columns(7)
    for col, (label, key) in zip(cols, [("Total", "total"), ("Pending", "pending"), ("In progress", "in_progress"), ("Blocked", "blocked"),
                                        ("Done", "done"), ("Overdue", "overdue"), ("Unassigned", "unassigned")]):
        col.metric(label, s[key])
    tasks = db.list_tasks(conn)
    if not tasks:
        st.info("No tasks yet. Add some in tab 1, or run `python -m scripts.automation --once` to load the inbox folder.")
    else:
        df = pd.DataFrame(tasks)
        c1, c2, c3 = st.columns(3)
        c1.caption("Tasks by status")
        c1.bar_chart(df["status"].value_counts().reindex(config.STATUSES, fill_value=0))
        c2.caption("Tasks by priority")
        c2.bar_chart(df["priority"].value_counts().reindex(config.PRIORITIES, fill_value=0))
        open_df = df[df["status"] != "Done"]
        c3.caption("Open tasks per person")
        c3.bar_chart(open_df["assignee"].fillna("UNASSIGNED").value_counts())

        f1, f2, f3 = st.columns(3)
        fs = f1.multiselect("Status", config.STATUSES, default=[x for x in config.STATUSES if x != "Done"])
        fp = f2.multiselect("Priority", config.PRIORITIES, default=config.PRIORITIES)
        people = sorted({t["assignee"] for t in tasks if t["assignee"]})
        fw = f3.multiselect("Assignee", people + ["(unassigned)"], default=[])
        view = [t for t in tasks if t["status"] in fs and t["priority"] in fp
                and (not fw or (t["assignee"] or "(unassigned)") in fw)]

        def alert(t):
            if t["status"] == "Done":
                return ""
            if t["deadline"] and t["deadline"] < today.isoformat():
                return "🚨 OVERDUE"
            if t["deadline"] == today.isoformat():
                return "⏰ DUE TODAY"
            if not t["assignee"]:
                return "❓ UNASSIGNED"
            return ""
        table = pd.DataFrame([{
            "ID": t["id"], "Task": t["title"], "Assignee": t["assignee"], "Deadline": pd.to_datetime(t["deadline"]).date() if t["deadline"] else None,
            "Priority": t["priority"], "Status": t["status"], "Category": t["category"], "Alert": alert(t), "Why": t["reason"]} for t in view])
        st.caption("Edit status, priority, assignee or deadline directly in the table, then press Save.")
        edited = st.data_editor(table, hide_index=True, use_container_width=True, key="dash_editor", disabled=["ID", "Alert", "Why", "Category"],
                                column_config={"Priority": st.column_config.SelectboxColumn(options=config.PRIORITIES),
                                               "Status": st.column_config.SelectboxColumn(options=config.STATUSES),
                                               "Deadline": st.column_config.DateColumn(format="YYYY-MM-DD")})
        if st.button("💾 Save table changes"):
            n = 0
            for _, e in edited.iterrows():
                n += db.update_task(conn, int(e["ID"]), changed_by="dashboard", title=e["Task"],
                                    assignee=e["Assignee"] if pd.notna(e["Assignee"]) else None,
                                    deadline=e["Deadline"].isoformat() if pd.notna(e["Deadline"]) and e["Deadline"] else None,
                                    priority=e["Priority"], status=e["Status"])
            st.success(f"{n} task(s) updated.")
            st.rerun()
        st.download_button("⬇️ Download tasks as CSV", pd.DataFrame(tasks).drop(columns=["steps", "dedupe_key"]).to_csv(index=False), "tasks.csv", "text/csv")

# ------------------------------------------------------------------ 3. action plan
with tab_plan:
    tasks = db.list_tasks(conn)
    if not tasks:
        st.info("Add tasks first.")
    else:
        issues = validate(tasks, today)
        plan = build_plan(tasks, today, issues)
        st.subheader(f"Action plan for {today.strftime('%A, %d %B %Y')}")
        st.caption("High priority first, then earliest deadline. Finished tasks are left out.")
        md = [f"# Action plan - {today.isoformat()}\n"]
        for g in GROUPS:
            items = plan["groups"].get(g)
            if not items:
                continue
            st.markdown(f"### {g}  ({len(items)})")
            md.append(f"## {g}")
            for it in items:
                with st.expander(f"{PRIO_ICON.get(it['priority'], it['priority'])} · {it['title']} — {it['assignee']}" + (f" · due {it['deadline']}" if it["deadline"] else "")):
                    for i, step in enumerate(it["steps"], 1):
                        st.write(f"{i}. {step}")
                md.append(f"- **{it['title']}** ({it['assignee']}, {it['priority']}, due {it['deadline'] or 'n/a'})")
                md += [f"  - {x}" for x in it["steps"]]
        if plan["risks"]:
            st.markdown("### ⚠️ Risks and gaps")
            md.append("## Risks and gaps")
            for r in plan["risks"]:
                st.write("• " + r)
                md.append("- " + r)
        st.download_button("⬇️ Download plan (Markdown)", "\n".join(md), "action_plan.md")

# ------------------------------------------------------------------ 4. status & alerts
with tab_status:
    a, b = st.columns(2)
    with a:
        st.subheader("Update status from a message")
        st.caption("Examples: *Rahul finished the login fix* · *blocked: budget sheet - waiting for approval* · *#3 done*")
        upd = st.text_area("Paste one or more update messages", height=130, key="upd")
        if st.button("Apply updates", disabled=not upd.strip()):
            res = apply_updates(conn, upd, today)
            for x in res["applied"]:
                st.success(f"#{x['task_id']} {x['title']}: {x['old']} → {x['new']}")
            for u in res["unmatched"]:
                st.warning(f"No matching task for: {u}")
            if not res["applied"] and not res["unmatched"]:
                st.info("No status words found in the message.")
    with b:
        st.subheader("Pending-task notifications")
        st.caption("Overdue, due today, due tomorrow and unassigned tasks. Each reminder is sent once per day, and logged to logs/notifications.log.")
        if st.button("🔔 Run reminders now"):
            sent = notifier.run_reminders(conn, today, console=False)
            st.success(f"{len(sent)} new reminder(s) sent.") if sent else st.info("Nothing new to send today.")
        nots = db.notifications(conn, 50)
        if nots:
            st.dataframe(pd.DataFrame(nots)[["created_at", "kind", "recipient", "message", "channels"]], hide_index=True, use_container_width=True)
    st.subheader("Change history (audit trail)")
    h = db.history(conn, 100)
    if h:
        st.dataframe(pd.DataFrame(h), hide_index=True, use_container_width=True)
    st.subheader("Run the automation in the background")
    st.code("python -m scripts.automation --watch --interval 60", language="bash")
    st.caption("Drop an email / chat / notes file into the inbox/ folder and its tasks are recorded automatically. "
               "A file named update_*.txt is applied as status updates.")

# ------------------------------------------------------------------ 5. prompts
with tab_prompts:
    st.subheader("Prompt chain")
    st.markdown("**Text → ① Extract → ② Classify → ③ Prioritise → ④ Plan → ⑤ Validate → Database → Dashboard / Reminders**")
    v = st.radio("Prompt version", config.PROMPT_VERSIONS, index=2, horizontal=True, key="pv")
    st.caption(VERSIONS[v]["description"])
    for stage in ("single", "system", "extract", "classify", "prioritise", "plan", "selfcheck"):
        if VERSIONS[v].get(stage):
            with st.expander(stage.upper()):
                st.code(VERSIONS[v][stage], language="text")
