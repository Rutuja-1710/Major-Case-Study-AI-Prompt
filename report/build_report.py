"""Builds the final PDF report from the real results in results/. Re-run after running your own LLM tests:
   python report/build_report.py
"""
import csv, glob, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (Image, PageBreak, Paragraph, Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle, KeepTogether)
from PIL import Image as PILImage
from assistant import prompts

R = "results"
OUT = "report/Case_Study_3_AI_Task_Management_Assistant_Report.pdf"
ss = getSampleStyleSheet()
B = ParagraphStyle("B", parent=ss["BodyText"], fontName="Helvetica", fontSize=10, leading=14, spaceAfter=6)
H1 = ParagraphStyle("H1", parent=ss["Heading1"], fontName="Helvetica-Bold", fontSize=16, spaceBefore=10, spaceAfter=8, textColor=colors.HexColor("#1A365D"))
H2 = ParagraphStyle("H2", parent=ss["Heading2"], fontName="Helvetica-Bold", fontSize=12, spaceBefore=8, spaceAfter=5, textColor=colors.HexColor("#2B6CB0"))
CODE = ParagraphStyle("C", fontName="Courier", fontSize=7.5, leading=9.5, backColor=colors.HexColor("#F4F4F4"), borderPadding=4, spaceAfter=8)
CAP = ParagraphStyle("CAP", parent=B, fontSize=8.5, textColor=colors.HexColor("#555555"), alignment=1)
SM = ParagraphStyle("SM", parent=B, fontSize=8, leading=10, spaceAfter=0)
TITLE = ParagraphStyle("T", parent=ss["Title"], fontName="Helvetica-Bold", fontSize=26, leading=32, textColor=colors.HexColor("#1A365D"))


def P(t, s=B): return Paragraph(t, s)
def bullets(items): return [P("&bull; " + i) for i in items]


def table(data, widths=None, head=True, fs=8):
    data = [[Paragraph(str(c), SM) if isinstance(c, str) else c for c in row] for row in data]
    t = Table(data, colWidths=widths, repeatRows=1 if head else 0)
    st = [("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#BBBBBB")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
          ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
    if head:
        st += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DCE8F7"))]
    t.setStyle(TableStyle(st))
    return t


def img(path, width):
    w, h = PILImage.open(path).size
    return Image(path, width=width, height=width * h / w)


def pct(x): return "n/a" if x is None else f"{round(x * 100)}%"


off = json.load(open(f"{R}/test_results_offline_rules.json"))
before = json.load(open(f"{R}/holdout_before_fixes.json"))
llm = {}
for f in glob.glob(f"{R}/test_results_*_V*.json"):
    d = json.load(open(f)); llm[(d["engine"], d["prompt"])] = d

story = []
# ---------------------------------------------------------------- title page
story += [Spacer(1, 5 * cm), P("Case Study 3", ParagraphStyle("x", parent=B, fontSize=14, alignment=1)),
          P("AI-Based Daily Task &amp; Priority Management Assistant", TITLE), Spacer(1, 1 * cm),
          P("Final Report", ParagraphStyle("y", parent=B, fontSize=14, alignment=1)), Spacer(1, 3 * cm),
          P("<b>Name:</b> Rutuja Lokhande", ParagraphStyle("z", parent=B, fontSize=13, alignment=1)),
          P("<b>Roll No.:</b> 150096725202", ParagraphStyle("z", parent=B, fontSize=13, alignment=1)),
          P("<b>Cohort:</b> Larry Page", ParagraphStyle("z", parent=B, fontSize=13, alignment=1)), PageBreak()]

# ---------------------------------------------------------------- 1 intro
story += [P("1. Problem and objectives", H1),
          P("A project team receives work through emails, chat messages and meeting discussions. Because the tasks are scattered and unstructured, "
            "owners and deadlines are missed. This project builds an AI task assistant that reads unstructured text, extracts tasks, assigns a category "
            "and a priority, produces an organised action plan and tracks progress on a dashboard, with automatic recording, status updates and reminders."),
          P("How each learning outcome is met", H2),
          table([["Outcome", "Where it is addressed"],
                 ["1. AI assistants and productivity", "Whole system; dashboard, daily action plan, reminders (sections 4 and 8)"],
                 ["2. Extract tasks from unstructured information", "Extraction prompt and rule engine tested on email, chat and meeting-note inputs (sections 5 and 7)"],
                 ["3. Task decomposition and prompt chaining", "Four chained prompts; each task is broken into 2-4 steps (section 5)"],
                 ["4. Evaluate accuracy of AI priorities", "Answer key of human-labelled priorities, accuracy and within-one-level scores, AI-vs-rubric mismatch flag (section 7)"]],
                [5.5 * cm, 11 * cm]), Spacer(1, 6)]

# ---------------------------------------------------------------- 2 architecture
story += [P("2. System design and workflow", H1),
          P("Text enters through a pasted message, a manual form or an inbox folder. A four-step prompt chain (extract, classify, prioritise, plan) turns it into "
            "structured tasks. Dates are resolved in plain Python because language models are unreliable at date arithmetic: the model only copies the deadline words "
            "(for example 'by Friday') and <font face='Courier'>dates.py</font> converts them to a real date. A validator then merges duplicates and raises flags before the tasks are "
            "stored in SQLite. The dashboard and the automation job both read from that database."),
          img("docs/workflow_diagram.png", 17 * cm), P("Figure 1. Workflow diagram", CAP),
          P("Free AI options", H2),
          P("The assistant supports Ollama (runs locally, no account, no usage cap), the Google Gemini API free tier and the Groq free tier. A built-in offline rule engine "
            "is used as a baseline and as an automatic fallback: if the chosen AI is unreachable or out of free quota, that stage falls back to the rules and a warning is recorded, "
            "so the app never stops during a demonstration."),
          table([["Layer", "Choice", "Why"],
                 ["Interface", "Streamlit (Python)", "Free, quick dashboards, editable tables"],
                 ["AI", "Ollama (main); Gemini or Groq (switch)", "Free; no card needed"],
                 ["Storage", "SQLite", "Built in to Python; stored records and audit trail"],
                 ["Automation", "Python job (schedule loop), SMTP, Telegram bot", "Free; no extra services"]],
                [3 * cm, 6 * cm, 7.5 * cm]), PageBreak()]

# ---------------------------------------------------------------- 3 implementation
story += [P("3. Implementation", H1),
          table([["File", "Responsibility"],
                 ["app.py", "Streamlit dashboard: add tasks, dashboard, action plan, status and alerts, prompt viewer"],
                 ["assistant/prompts.py", "Prompt versions V1, V2, V3"],
                 ["assistant/pipeline.py", "Prompt chain, merging, fallback to rules, post-processing"],
                 ["assistant/llm.py", "Ollama, Gemini and Groq clients, JSON repair, retry on rate limit"],
                 ["assistant/rules_engine.py", "Offline extraction, categorisation, prioritisation"],
                 ["assistant/dates.py", "Relative-date resolution (tomorrow, next Monday, 14/12, end of month)"],
                 ["assistant/scoring.py", "Transparent priority rubric"],
                 ["assistant/validators.py", "Duplicate merging and flags"],
                 ["assistant/planner.py", "Action plan grouped by Overdue, Today, Tomorrow, This week, Later"],
                 ["assistant/db.py, notifier.py, status_updater.py", "Storage, reminders, automatic status updates"],
                 ["scripts/automation.py", "Inbox watcher + status updates + reminders"],
                 ["scripts/run_tests.py", "Scores each scenario against the answer key"]],
                [5.5 * cm, 11 * cm]),
          P("Priority rubric", H2),
          P("The same rubric is written into the V3 prompt, used by the offline engine and used to check the AI's answers. Score = urgency points + wording points."),
          table([["Urgency (from deadline)", "Points", "Wording", "Points"],
                 ["Overdue", "6", "First urgent / critical / blocker / production / crash / ASAP word", "+4"],
                 ["Due today", "5", "Each extra urgent word", "+2"],
                 ["Due tomorrow", "4", "Client, release, invoice, audit, review words (per distinct word, max 2)", "+1 each"],
                 ["2 to 7 days", "3", "Optional / no rush / whenever / sometime", "-2"],
                 ["8 to 14 days", "2", "High if total is 6 or more, Medium 3 to 5, Low 2 or less", ""],
                 ["Later or no deadline", "1", "", ""]], [3.8 * cm, 1.6 * cm, 9.2 * cm, 1.9 * cm]),
          P("Dashboard", H2),
          img("docs/screenshots/2_dashboard.png", 15 * cm), P("Figure 2. Dashboard: KPIs, charts, filters and editable task table (screenshot taken with demo data)", CAP), PageBreak()]

# ---------------------------------------------------------------- 4 prompts
story += [P("4. Prompt engineering", H1),
          P("Three prompt versions were designed, each fixing weaknesses of the one before. The full text of every prompt is in <font face='Courier'>assistant/prompts.py</font>."),
          table([["Version", "Design", "Expected weakness it addresses"],
                 ["V1 baseline", "One short prompt asks for tasks, owners, deadlines, category, priority and a plan in one go; loose JSON.", "Starting point. Without today's date the model cannot rank urgency; one big task invites missed tasks and invented owners."],
                 ["V2 chain", "Four focused prompts: extract, classify, prioritise, plan. Fixed JSON schema and fixed label sets. Each step receives the previous step's output by task id.", "Smaller steps are easier for small local models; valid labels guaranteed. Still has no date context or rules for missing information."],
                 ["V3 refined", "V2 plus role and today's date, rules (null instead of guessing owner or deadline, ignore chatter, split compound tasks, latest deadline wins), one worked example, the scoring rubric with ISO deadlines, workload rules in the plan and a self-check step.", "Reduces invented assignees, makes priorities reproducible and flags conflicts."]],
                [2.3 * cm, 8 * cm, 6.2 * cm]),
          P("V3 extraction prompt (abridged)", H2),
          Preformatted(prompts.V3_EXTRACT.split("Example")[0].format(text="...").strip() + "\n...", CODE),
          P("V3 prioritisation prompt", H2),
          Preformatted(prompts.V3_PRIORITISE.format(today="2026-12-07", tasks_json="[...]").strip(), CODE)]

if llm:
    story += [P("Generated outputs and comparison", H2)]
    rows = [["Engine", "Prompt", "Task F1", "Assignee", "Deadline", "Priority", "Priority +/-1", "Status", "Flags"]]
    for (e, v), d in sorted(llm.items()):
        o = d["overall"]; rows.append([e, v] + [pct(o[k]) for k in ["task_f1", "assignee_accuracy", "deadline_accuracy", "priority_accuracy", "priority_within_one", "status_accuracy", "flag_recall"]])
    story.append(table(rows, [2 * cm, 1.4 * cm] + [1.9 * cm] * 7))
else:
    story += [P("Generated outputs", H2),
              P("The offline rule engine does not use prompts, so it cannot produce output for V1, V2 and V3. The prompt outputs and the V1 / V2 / V3 comparison are produced by "
                "<font face='Courier'>python -m scripts.run_prompt_versions --engine ollama</font>, which stores every model reply in results/ and writes "
                "<font face='Courier'>results/prompt_versions_ollama.md</font>. <b>[Insert that comparison table and the generated JSON here before submission.]</b>")]
story.append(PageBreak())

# ---------------------------------------------------------------- 5 dataset
ds = list(csv.DictReader(open("data/tasks_dataset.csv", encoding="utf-8")))
story += [P("5. Task dataset", H1),
          P(f"The dataset (<font face='Courier'>data/tasks_dataset.csv</font>) holds {len(ds)} human-labelled tasks from six texts: three emails, one chat log and one set of meeting notes, plus one unseen hold-out email. "
            "Each row has the responsible person, deadline (reference date Monday 7 December 2026), priority, status, category and the flags a correct system should raise. "
            "Labels were written before any test was run, using this rule: High = urgent or blocking wording, due today or overdue, or due tomorrow with client or audit impact; "
            "Medium = due within 7 days; Low = no deadline, more than 7 days away or explicitly optional. Finished tasks are not scored for priority or deadline."),
          table([["ID", "Keywords", "Assignee", "Deadline", "Priority", "Status", "Category", "Flags"]] +
                [[r["task_id"], r["keywords"], r["assignee"] or "-", r["deadline"] or "-", r["priority"] or "-", r["status"], r["category"], r["expected_flags"].replace(",", ", ")] for r in ds],
                [1.1 * cm, 2.6 * cm, 1.5 * cm, 1.9 * cm, 1.4 * cm, 1.7 * cm, 3 * cm, 3.4 * cm]), PageBreak()]

# ---------------------------------------------------------------- 6 testing
sc = off["scenarios"]
story += [P("6. Output validation and testing", H1),
          P("Five scenarios were run, including conflicting deadlines (scenario 2) and incomplete responsibilities (scenario 3). Each result is compared with the answer key. "
            "Metrics: task recall and precision, accuracy of assignee, deadline, priority (exact, and within one level), status, category, and recall of the expected flags. "
            "Invented assignees are counted separately because guessing an owner is the most harmful AI error for this use case."),
          table([["#", "Scenario", "What it tests"]] + [[str(i + 1), s["scenario"].split(" - ", 1)[1], s["focus"]] for i, s in enumerate(s for s in sc if not s["holdout"])], [0.8 * cm, 5.2 * cm, 10.5 * cm]), Spacer(1, 8),
          P("Results: offline rule engine (development set)", H2)]
rows = [["Scenario", "Tasks found", "Task F1", "Assignee", "Deadline", "Priority", "+/-1", "Status", "Category", "Flags", "Verdict"]]
for i, s in enumerate(x for x in sc if not x["holdout"]):
    rows.append([f"S{i + 1}", f"{s['expected_tasks']}/{s['expected_tasks']}" if s["task_recall"] == 1 else f"{round(s['task_recall'] * s['expected_tasks'])}/{s['expected_tasks']}",
                 pct(s["task_f1"]), pct(s["assignee_accuracy"]), pct(s["deadline_accuracy"]), pct(s["priority_accuracy"]), pct(s["priority_within_one"]), pct(s["status_accuracy"]), pct(s["category_accuracy"]), pct(s["flag_recall"]), s["verdict"]])
o = off["overall"]
rows.append(["Mean", "", pct(o["task_f1"]), pct(o["assignee_accuracy"]), pct(o["deadline_accuracy"]), pct(o["priority_accuracy"]), pct(o["priority_within_one"]), pct(o["status_accuracy"]), pct(o["category_accuracy"]), pct(o["flag_recall"]), ""])
story += [table(rows, [1.2 * cm, 1.7 * cm] + [1.45 * cm] * 8 + [1.6 * cm]),
          P("<b>Important honesty note.</b> The rule engine was developed while looking at these five texts, so these scores are optimistic and show that the pipeline, rubric and validator "
            "work end to end; they are not a measure of how it behaves on new text. A sixth email that was <b>not</b> used while building was therefore held out.", B)]
h = [s for s in sc if s["holdout"]][0]
hb = [s for s in before["scenarios"] if s["holdout"]][0]
story += [P("Hold-out check on unseen text", H2),
          table([["", "Task F1", "Assignee", "Deadline", "Priority", "Status", "Category", "Flags"],
                 ["First run (before any change)"] + [pct(hb[k]) for k in ["task_f1", "assignee_accuracy", "deadline_accuracy", "priority_accuracy", "status_accuracy", "category_accuracy", "flag_recall"]],
                 ["After fixing two bugs it exposed"] + [pct(h[k]) for k in ["task_f1", "assignee_accuracy", "deadline_accuracy", "priority_accuracy", "status_accuracy", "category_accuracy", "flag_recall"]]],
                [4.4 * cm] + [1.7 * cm] * 7),
          P("The hold-out exposed two real bugs, fixed afterwards: 'is going to' was read as in-progress, and 'back up' was not a known action verb. The first-run row is the honest estimate for unseen text. "
            "Remaining misses are genuine limitations: 'before the weekend' is not converted to a date, the sender 'I' is not resolved when the e-mail has no From line, and some categories are ambiguous."),
          P("What the validator caught", H2),
          table([["Scenario", "Validation result"],
                 ["S2 Conflicting deadlines", "Rahul had three tasks due on the same Thursday: WORKLOAD_CLASH flagged on all three. 'Release notes' was given as Wednesday and Tuesday: merged into one task with the earlier date and DEADLINE_CONFLICT. The security checklist (Friday vs 'the 10th') was flagged in the same way."],
                 ["S3 Incomplete responsibilities", "Five tasks with no owner and six with no deadline were flagged UNASSIGNED / NO_DEADLINE; no owner was invented (0 of 5 unassigned tasks received a guessed assignee)."],
                 ["S5 Overdue and status", "Tax filing due on 1 Dec was flagged OVERDUE and ranked High; finished, in-progress and blocked work was recognised from wording."]],
                [4.2 * cm, 12.3 * cm]),
          P("Evaluating AI priorities (outcome 4)", H2),
          P("Priority accuracy is the share of open tasks whose label equals the human label; within-one counts a High/Low swap as wrong but Medium/High as near. When an AI engine is used, "
            "each task is also checked against the rubric and a PRIORITY_MISMATCH flag is raised when the AI disagrees, so the team lead can review exactly those cases. "
            "Where the offline engine missed (S5), the cause was a Medium label for a blocked task that the rubric scores Low, which shows the rubric does not treat 'blocked' as urgent: a limitation to note."),
          PageBreak()]

# ---------------------------------------------------------------- 7 automation
log = open(f"{R}/automation_run.txt", encoding="utf-8").read().splitlines()
story += [P("7. Automation and stored records", H1),
          P("<font face='Courier'>python -m scripts.automation --watch</font> checks the inbox folder, records tasks, applies status updates and sends reminders. "
            "Reminders (overdue, due today, due tomorrow, unassigned) are written to <font face='Courier'>logs/notifications.log</font> and to a database table, and are sent once per task per day. "
            "E-mail (SMTP) and Telegram channels are implemented and switch on when their environment variables are set; they could not be exercised from the build environment, so only the log and console channels were tested."),
          P("Output of one automation run (3 inbox files recorded, 3 status updates applied, 9 reminders):", B),
          Preformatted("\n".join(l[:118] for l in log), ParagraphStyle("c2", parent=CODE, fontSize=6.3, leading=8)),
          img("docs/screenshots/4_status_alerts.png", 15 * cm), P("Figure 3. Status updates, reminder log and change history stored in the database", CAP),
          img("docs/screenshots/3_action_plan.png", 15 * cm), P("Figure 4. Generated action plan grouped by time horizon, with steps per task", CAP), PageBreak()]

# ---------------------------------------------------------------- 8 limits / conclusion
story += [P("8. Limitations and future work", H1)] + bullets([
    "Offline rules are keyword-based and English only; results shown are from the rule engine. Re-run <font face='Courier'>scripts.run_prompt_versions</font> with Ollama to compare V1, V2 and V3 on a real model.",
    "Test scenarios and answer keys were written by the author, so they reflect one person's judgement of priority.",
    "'Blocked' work and dependencies between tasks are not part of the rubric.",
    "Free-tier APIs have rate limits and can change; Ollama avoids this but needs a laptop with enough memory (a 3B-parameter model fits in about 8 GB RAM).",
    "Future work: read mail directly through IMAP, a calendar integration, learning the rubric weights from team feedback."])
story += [P("9. Conclusion", H1),
          P("The assistant converts emails, chats and meeting notes into categorised, prioritised tasks, flags missing owners, missing deadlines, overdue work and conflicts, "
            "generates an action plan, and tracks progress with automatic status updates and reminders. Splitting the work into a prompt chain, resolving dates in code, "
            "and checking AI answers against a transparent rubric made the output easier to validate than a single prompt. All components run on free tools.")]
story += [P("References", H2)] + bullets([
    "Ollama documentation, https://ollama.com",
    "Google AI Studio and Gemini API rate limits, https://ai.google.dev/gemini-api/docs/rate-limits",
    "Groq Console rate limits, https://console.groq.com/docs/rate-limits",
    "Streamlit documentation, https://docs.streamlit.io"])


def footer(c, d):
    c.setFont("Helvetica", 8); c.setFillColor(colors.grey)
    if d.page > 1:
        c.drawCentredString(A4[0] / 2, 1 * cm, f"Case Study 3 - AI Task & Priority Management Assistant - page {d.page}")


SimpleDocTemplate(OUT, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=2 * cm, bottomMargin=2 * cm,
                  title="Case Study 3 - AI-Based Daily Task & Priority Management Assistant", author="Rutuja Lokhande").build(story, onFirstPage=footer, onLaterPages=footer)
print("built", OUT)
