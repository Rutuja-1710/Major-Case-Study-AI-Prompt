"""Prompt versions used by the LLM engines.

V1  - baseline: one short prompt does everything (no chaining, no date, loose schema).
V2  - prompt chaining: four focused prompts (extract -> classify -> prioritise -> plan)
      with a fixed JSON schema and fixed label sets.
V3  - V2 + role, today's date, few-shot example, explicit rules for missing information,
      the priority rubric, workload rules in the plan and a self-check step.

Every prompt asks for JSON only. Placeholders in {braces} are filled by pipeline.py.
"""
from .config import CATEGORIES

CATS = ", ".join(CATEGORIES)

# ----------------------------------------------------------------------------- V1
V1_SINGLE = """Read the text below and list all the tasks in it. For each task give the
description, who is responsible, the deadline, a category and a priority (High, Medium or Low).
Also write a short action plan. Reply in JSON.

TEXT:
{text}
"""

# ----------------------------------------------------------------------------- V2
V2_EXTRACT = """You extract tasks from unstructured work messages.
Return ONLY JSON: {{"tasks":[{{"id":"T1","title":"...","assignee":"name or null","deadline_text":"words from the text or null","status":"Pending|In Progress|Blocked|Done"}}]}}

TEXT:
{text}
"""

V2_CLASSIFY = """Classify each task into exactly one category from: {cats}.
Return ONLY JSON: {{"tasks":[{{"id":"T1","category":"..."}}]}}

TASKS:
{tasks_json}
"""

V2_PRIORITISE = """Assign a priority (High, Medium or Low) to each task using its deadline and wording.
Return ONLY JSON: {{"tasks":[{{"id":"T1","priority":"High|Medium|Low","reason":"short reason"}}]}}

TASKS:
{tasks_json}
"""

V2_PLAN = """Create an ordered action plan for these tasks. Break each task into 2-4 small steps.
Return ONLY JSON: {{"plan":[{{"id":"T1","order":1,"steps":["step 1","step 2"]}}]}}

TASKS:
{tasks_json}
"""

# ----------------------------------------------------------------------------- V3
V3_SYSTEM = """You are a careful project-coordination assistant. You never invent facts.
If a person or a deadline is not stated in the text, use null. Today's date is {today} ({weekday})."""

V3_EXTRACT = """TASK EXTRACTION
Find every actionable task in the text below (emails, chat messages, meeting notes).

Rules:
1. A task is something someone must DO. Ignore greetings, thanks, opinions and status chatter.
2. Split a sentence with two separate actions into two tasks.
3. assignee: the person named as responsible ("Priya will...", "@Rahul", "ask Meera to..."). "I'll..." means the speaker.
   "we", "someone", "the team" or nobody named -> null. NEVER guess an assignee.
4. deadline_text: copy the deadline words exactly as written ("by Friday", "tomorrow EOD"). null if none. If a deadline was revised
   ("actually move it to Monday"), use the latest one.
5. status: Done if the text says it is already finished, In Progress if someone is working on it, Blocked if waiting/stuck, else Pending.
6. Each task gets an id T1, T2, ... in order of appearance.

Example
TEXT: "Rahul: I'll fix the login bug by tomorrow. Also someone should update the user guide. Thanks all!"
OUTPUT: {{"tasks":[{{"id":"T1","title":"Fix the login bug","assignee":"Rahul","deadline_text":"by tomorrow","status":"Pending"}},{{"id":"T2","title":"Update the user guide","assignee":null,"deadline_text":null,"status":"Pending"}}]}}

Return ONLY JSON in exactly that shape.

TEXT:
{text}
"""

V3_CLASSIFY = """TASK CLASSIFICATION
Choose exactly one category per task from this list: {cats}.
Use the meaning of the task, not just one keyword (for example "send the invoice to the client" is Finance/Admin).
Return ONLY JSON: {{"tasks":[{{"id":"T1","category":"..."}}]}}

TASKS:
{tasks_json}
"""

V3_PRIORITISE = """PRIORITISATION
Today is {today}. Score every task with this rubric, add the points, then convert to a label.

Urgency points from the deadline: overdue=6, due today=5, due tomorrow=4, in 2-7 days=3, in 8-14 days=2, later=1, no deadline=1.
Wording points: urgent/critical/blocker/blocks others/production issue/crash/escalation/ASAP/immediately: +4 for the first such word, +2 for each extra one.
Client, customer, release, demo, invoice, payment, audit, tax, review wording: +1 per distinct word, maximum +2.
Optional/no rush/whenever/sometime/at some point: -2.
Label: total >= 6 -> High, 3 to 5 -> Medium, 2 or less -> Low.

Return ONLY JSON: {{"tasks":[{{"id":"T1","score":7,"priority":"High","reason":"due tomorrow + client escalation"}}]}}

TASKS (deadline_iso is already converted for you; null means no deadline):
{tasks_json}
"""

V3_PLAN = """ACTION PLAN
Today is {today}. Build a realistic plan from these prioritised tasks.

Rules:
1. Order: High before Medium before Low, then the earliest deadline first.
2. Break each task into 2-4 concrete steps (verbs first).
3. If one person has 3 or more tasks due on the same day, add a warning to "risks".
4. If a task has no assignee or no deadline, add it to "risks" with what is missing.
5. Do not change priorities, assignees or deadlines.

Return ONLY JSON:
{{"plan":[{{"id":"T1","order":1,"steps":["..."]}}],"risks":["..."]}}

TASKS:
{tasks_json}
"""

V3_SELFCHECK = """SELF-CHECK
Compare the text with the extracted tasks. List any actionable task in the text that is missing, and any task that is not
really in the text. Return ONLY JSON: {{"missing":["..."],"invented":["T3"]}}

TEXT:
{text}

TASKS:
{tasks_json}
"""

VERSIONS = {
    "V1": {"description": "Baseline: one prompt, no chaining, no date context",
           "single": V1_SINGLE},
    "V2": {"description": "Prompt chain with fixed JSON schema and fixed label sets",
           "system": "", "extract": V2_EXTRACT, "classify": V2_CLASSIFY,
           "prioritise": V2_PRIORITISE, "plan": V2_PLAN},
    "V3": {"description": "Chain + role/date, rules for missing data, few-shot example, rubric, self-check",
           "system": V3_SYSTEM, "extract": V3_EXTRACT, "classify": V3_CLASSIFY,
           "prioritise": V3_PRIORITISE, "plan": V3_PLAN, "selfcheck": V3_SELFCHECK},
}
