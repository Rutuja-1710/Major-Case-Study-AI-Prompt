# Demonstration video script (about 6 minutes)
Record with OBS Studio (free) or your phone's screen recorder. Say each bold line aloud; do the action beside it.

**0:00 Intro (20 s)** - "Teams lose track of tasks spread over emails, chats and meetings. This assistant turns that text into a prioritised plan." Show the dashboard title.

**0:20 Workflow (40 s)** - Open docs/workflow_diagram.png. "Text goes through four chained prompts: extract, classify, prioritise, plan. Dates are resolved in code, a validator adds flags, and everything is stored in SQLite."

**1:00 Choose the engine (30 s)** - Sidebar: select Ollama, prompt V3, click Test AI connection. "If the AI is down, the app falls back to offline rules."

**1:30 Extract tasks (60 s)** - Tab 1: load sample "s2_conflicting_deadlines", click Extract. Point at: owner, deadline, priority, the Why column, the Flags column. "Rahul has three tasks due Thursday, so it flags a workload clash. Release notes had two deadlines, so it flags a conflict and uses the earlier one." Edit one cell, click Save.

**2:30 Incomplete information (40 s)** - Load s3_incomplete_responsibilities, Extract. "No owner is invented; unassigned and no-deadline tasks are flagged."

**3:10 Manual entry (20 s)** - Add a task with the manual form.

**3:30 Dashboard (50 s)** - Tab 2: KPIs, charts, filters; change a status in the table and Save.

**4:20 Action plan (30 s)** - Tab 3: Overdue / Today / Tomorrow groups, steps, risks; download the plan.

**4:50 Automation (50 s)** - Terminal: copy a file into inbox/, run `python -m scripts.automation --once`. Show the log lines: RECORDED, STATUS, NOTIFY. Show tab 4: notifications and change history. Open results/stored_task_records.csv.

**5:40 Testing and close (30 s)** - Show the results table from the report: five scenarios, hold-out check, and the honest limitations. "Everything runs on free tools."
