"""Offline rule-based engine (no AI, no internet, no cost).

It does the same four jobs as the LLM chain - extract, classify, prioritise, plan -
and is used (a) as a baseline to compare the AI against and (b) as an automatic
fallback when a free API quota is exhausted or Ollama is not running.
"""
from __future__ import annotations
import re
from datetime import date

from .dates import find_deadline, find_all_deadlines, REVISION
from .models import new_task, iso
from .planner import default_steps
from .scoring import score_task

NAME = r"[A-Z][a-z]{1,15}"

VERBS = ["follow up", "set up", "back up", "sign off", "check in", "look into", "take over", "reach out", "hand over", "touch base", "catch up",
         "prepare", "send", "review", "update", "fix", "create", "finalize", "finalise", "schedule", "book", "call", "email", "share",
         "submit", "complete", "deploy", "test", "write", "draft", "design", "implement", "build", "check", "confirm", "organize",
         "organise", "arrange", "collect", "upload", "publish", "resolve", "investigate", "migrate", "order", "pay", "renew", "present",
         "approve", "prepare", "plan", "analyse", "analyze", "compile", "gather", "clean", "refactor", "merge", "release", "ship",
         "document", "record", "circulate", "forward", "reply", "respond", "inform", "notify", "remind", "assign", "finish", "cancel",
         "reschedule", "negotiate", "contact", "fill", "sort", "install", "configure", "debug", "monitor", "backup", "restore", "print",
         "sign", "verify", "validate", "estimate", "evaluate", "compare", "research", "demo", "make", "add", "remove", "change", "move",
         "pick", "buy", "get", "take", "handle", "own", "run", "start", "close", "open", "raise", "log", "file", "set", "ping", "print",
         "revise", "rework", "redo", "proofread", "translate", "onboard", "train", "brief", "coordinate", "tidy", "label", "launch"]
VERB_RE = "|".join(sorted({re.escape(v) for v in VERBS}, key=len, reverse=True))
PARTICIPLES = {"sent": "send", "done": "do", "written": "write", "made": "make", "built": "build", "taken": "take", "given": "give",
               "held": "hold", "bought": "buy", "paid": "pay", "set": "set", "run": "run", "got": "get", "begun": "begin"}

STOP_NAMES = set("""We I The This That These Those It Please Also Can Could Will Would Should Let Make Ensure Remember Don't Need Team
Everyone Everybody Someone Somebody Anyone Anybody Client Customer Management Manager HR QA Dev IT He She They You Our Your My Then So And But
Next After Before Monday Tuesday Wednesday Thursday Friday Saturday Sunday January February March April May June July August September
October November December Action Note Notes Today Tomorrow Finally First Second Third Meanwhile Thanks Thank Hi Hello Ok Okay Yes No There Here
What When Who Why How If Once Do Did Does Is Are Was Were Has Have Had Not All Both Each Any Some Another One Two Subject From To Cc Date
Regards Best Cheers Dear Hey Agenda Attendees Decision Todo Meeting Re Fwd Project Sprint Release Server Jira Slack Zoom Teams Google
Reminder Urgent Important Update Status Done Pending Blocked Priority Deadline Due Issue Task Tasks Item Items Summary Minutes Discussion
Also Additionally Another Still Just Sure Great Good Cool Agreed Noted Right Well Now Later Soon Maybe Perhaps Honestly Quick Final Last""".split())

MODALS = r"(?:will|shall|should|must|needs? to|has to|have to|is to|are to|is going to|are going to|can|could|to|is responsible for|owns|would)"
CHAT_PREFIX = re.compile(r"^\s*(?:\[?\d{1,2}[:.]\d{2}\s*(?:am|pm)?\]?\s*[-–]?\s*)?(" + NAME + r")\s*:\s+(.+)$")
HEADER_LINE = re.compile(r"^\s*(subject|from|to|cc|bcc|date|sent|re|fwd|attendees|agenda|present|absent)\s*:\s*(.*)$", re.I)
NOISE = re.compile(r"^\s*(hi|hello|hey|dear|thanks|thank you|regards|best regards|best|cheers|sincerely|good (?:morning|afternoon|evening)|ok|okay|sure|noted|"
                   r"sounds good|great|cool|agreed|got it|yes|no|yep|nope|will do|lol|haha|congrats|nice|awesome|perfect|fine)\b[^.!?]{0,40}[.!?]*\s*$", re.I)
OPINION = re.compile(r"^\s*(i think|i feel|i guess|looks good|it looks|it seems|seems like|good job|great job|well done|congrats)\b", re.I)
DONE_RE = re.compile(r"\b(?:(?:already|just|has|have|had|was|were|is|are)\s+(?:been\s+)?(?:\w+\s+)?(?:sent|completed|finished|submitted|done|fixed|deployed|paid|booked|"
                     r"updated|shared|uploaded|resolved|merged|delivered|created|prepared|reviewed|confirmed|closed|published|signed|approved|cleared)|"
                     r"i(?:'ve| have)\s+(?:\w+\s+)?(?:sent|completed|finished|submitted|fixed|deployed|paid|booked|updated|shared|uploaded|resolved|merged|created|prepared|reviewed|confirmed))\b|✅|✔|\[x\]", re.I)
DONE_SIMPLE = re.compile(rf"\b(?:{NAME}|he|she|they|we)\s+(?:has\s+|have\s+|had\s+)?(?:already\s+|just\s+)?(?:completed|finished|submitted|deployed|sent|fixed|resolved|merged|"
                         r"delivered|uploaded|published|paid|booked|prepared|reviewed|shared|closed|signed|updated|created|confirmed)\b")
PAST_VERBS = "completed|finished|submitted|deployed|sent|fixed|resolved|merged|delivered|uploaded|published|paid|booked|prepared|reviewed|shared|closed|signed|updated|created|confirmed"
STATUS_SUBJECT = re.compile(rf"^\s*({NAME})\s+(?:(?:is|are|was|has|have|had|already|just|currently|now)\s+)*(?:working|blocked|waiting|stuck|started|{PAST_VERBS}|done|handling|looking|halfway)\b")
WORKING_ON = re.compile(r"\b(?:is |am |are |i'm |i am )?(?:currently )?(?:working on|started on|started|picking up|handling|looking into)\s+(?P<what>[^,;]+)", re.I)
INPROG_RE = re.compile(r"\b(working on|in progress|started|ongoing|halfway|half done|currently (?:\w+ing)|underway|midway|partly done|"
                       r"i(?:'m| am) (?!going)(?:\w+ing)|is (?!going)(?:\w+ing))\b", re.I)
BLOCKED_RE = re.compile(r"\b(blocked|waiting (?:for|on)|stuck|on hold|pending approval|can(?:'|’)?t proceed|depends on)\b", re.I)
REQUEST_Q = re.compile(r"\b(can|could|would|will) (you|someone|somebody|anyone)\b|^\s*who (can|will|is going to|could)\b", re.I)
TRIGGER = re.compile(r"\b(will|shall|should|must|needs? to|needs to be|has to|have to|had better|going to|supposed to|please|pls|can you|could you|would you|will you|"
                     r"make sure|ensure|don't forget|do not forget|remember to|let's|let us|todo|to-do|action item|action:|follow[- ]up|responsible for|owns|assigned to|"
                     r"take care of|take over|handle|owner|volunteer|i'll|we'll|i can|i'm going to)\b", re.I)
ACTION_RE = re.compile(rf"\b({VERB_RE})\b", re.I)
LEAD_FILLER = re.compile(r"^(?:\s*(?:also|and|next|ok|okay|so|btw|finally|then|one more thing|another thing|additionally|plus|oh|and also|action(?: item)?:|todo:|ai:)[,:]?\s+)+", re.I)
DEADLINE_ONLY = re.compile(r"^\s*(?:deadline|due(?: date)?|target|needed|required|must be done)\b.*", re.I)

SOURCE_HINTS = {"email": re.compile(r"^\s*(subject|from|to)\s*:", re.I | re.M),
                "meeting": re.compile(r"\b(attendees|agenda|minutes|action items?|meeting notes|mom:)\b", re.I)}

CAT_STEMS = {
    "Development": "fix bug code deploy backend frontend front-end back-end database implement merge pull.request refactor server login endpoint migrat build hotfix debug configure install module feature script integration pipeline checkout crash",
    "Design": "design mockup mock-up wireframe logo prototype layout figma banner poster brand",
    "Testing/QA": "test regression verify validate sanity bug.bash quality",
    "Documentation": "document docs report notes minutes write-up writeup readme manual spec guide proposal summary presentation slide deck checklist template",
    "Meeting/Communication": "schedule meeting call email e-mail follow.up message sync present demo inform notify reply respond standup stand-up invite announce circulate remind brief contact reach.out agenda share retro",
    "Finance/Admin": "invoice payment pay budget expense purchase order renew contract procure leave approv reimburse vendor licen tax salary quote bill financ accounting account payroll attendance kyc",
    "Research/Planning": "research analy investigate compar plan estimate evaluate explore benchmark study survey roadmap feasibility",
}
CAT_EXACT = {"Development": "api db ci pr repo repos repository", "Design": "ui ux", "Testing/QA": "qa uat", "Documentation": "doc sop", "Finance/Admin": "hr"}
CAT_PATTERNS = {}
for _cat, _stems in CAT_STEMS.items():
    _parts = [r"\b" + re.escape(w).replace(r"\.", r"[ \-]") + r"\w*" for w in _stems.split()]
    _ex = CAT_EXACT.get(_cat, "")
    if _ex:
        _parts.append(r"\b(?:" + "|".join(_ex.split()) + r")\b")
    CAT_PATTERNS[_cat] = re.compile("|".join(_parts), re.I)
CAT_ORDER = list(CAT_STEMS)
VERB_CATEGORY = {"test": "Testing/QA", "verify": "Testing/QA", "validate": "Testing/QA", "design": "Design", "deploy": "Development",
                 "fix": "Development", "debug": "Development", "implement": "Development", "refactor": "Development",
                 "merge": "Development", "migrate": "Development", "configure": "Development"}


def detect_source(text: str) -> str:
    if SOURCE_HINTS["email"].search(text):
        return "email"
    if SOURCE_HINTS["meeting"].search(text):
        return "meeting"
    lines = [l for l in text.splitlines() if l.strip()]
    chat = sum(1 for l in lines if CHAT_PREFIX.match(l))
    return "chat" if lines and chat / len(lines) >= 0.4 else "meeting"


def _names_in(s: str) -> list[str]:
    return [n for n in re.findall(NAME, s) if n not in STOP_NAMES and n.lower() not in VERBS]


def _is_name(n: str) -> bool:
    return bool(re.fullmatch(NAME, n)) and n not in STOP_NAMES and n.lower() not in VERBS


def _split_names(s: str) -> list[str]:
    return [n for n in re.split(r"\s*(?:,|&|\band\b)\s*", s) if n and _is_name(n)]


def find_assignee(sentence: str, speaker: str | None) -> tuple[str | None, bool]:
    """Return (assignee, is_first_person)."""
    s = sentence.strip()
    m = re.findall(r"@(\w+)", s)
    if m:
        return ", ".join(x.capitalize() for x in dict.fromkeys(m)), False
    m = re.search(rf"\b(?:assign(?:ed)?(?: this| it)?(?: task)? to|owner\s*[:\-]|owned by|responsible\s*[:\-]|handled by|led by|lead\s*[:\-])\s*({NAME}(?:\s*(?:,|&|and)\s*{NAME})*)", s)
    if m and _split_names(m.group(1)):
        return ", ".join(_split_names(m.group(1))), False
    m = re.search(rf"\bask(?:ing)?\s+({NAME})\s+to\b", s)
    if m and _is_name(m.group(1)):
        return m.group(1), False
    m = re.match(rf"^\s*({NAME}(?:\s*(?:,|&|and)\s*{NAME})*)\s*[,:\-]?\s*(?:please|pls|can you|could you|will you|would you)\b", s)
    if m and _split_names(m.group(1)):
        return ", ".join(_split_names(m.group(1))), False
    m = re.match(rf"^\s*({NAME}(?:\s*(?:,|&|and)\s*{NAME})*)\s+{MODALS}\b", s)
    if m and _split_names(m.group(1)):
        return ", ".join(_split_names(m.group(1))), False
    m = re.search(rf"\b({NAME}(?:\s*(?:,|&|and)\s*{NAME})*)\s+{MODALS}\b", s[1:])
    if m and _split_names(m.group(1)):
        return ", ".join(_split_names(m.group(1))), False
    m = re.search(rf"\b({NAME})\s*,?\s*(?:please|pls)\b", s)
    if m and _is_name(m.group(1)):
        return m.group(1), False
    m = STATUS_SUBJECT.match(s)
    if m and _is_name(m.group(1)):
        return m.group(1), False
    m = re.search(rf"\b(?:for|by)\s+({NAME})\s+to\b", s)
    if m and _is_name(m.group(1)):
        return m.group(1), False
    if re.search(r"\b(i'll|i will|i can|i'm going to|i am going to|i have to|i need to|let me|i've|i have|i'm|i am|i already|i just|my part|i should|i must)\b", s, re.I):
        return speaker, True
    return None, False


_VSET = {v for v in VERBS if " " not in v}


def _base(word: str) -> str:
    w = word.lower()
    if w in PARTICIPLES:
        return PARTICIPLES[w]
    cands = []
    if w.endswith("ied"):
        cands.append(w[:-3] + "y")
    if w.endswith("ed"):
        cands += [w[:-2], w[:-1], w[:-3]]
    for c in cands:
        if c in _VSET:
            return c
    return cands[0] if cands else w


def _resolve_pronoun(s: str, prev: str) -> str:
    """'Submit them' + previous clause 'The tax filing documents were due...' -> 'Submit the tax filing documents'."""
    if not prev:
        return s
    prev = re.sub(r"^(?:yes|no|ok|okay|yeah|so)[,\s]+", "", prev.strip(), flags=re.I)
    subj = re.split(r"\s+(?:were|was|are|is|has|have|had|will|should|came)\b", prev, maxsplit=1)[0].strip()
    if 1 <= len(subj.split()) <= 6:
        if subj.split()[0].lower() in {"the", "a", "an", "this", "that"}:
            subj = subj[:1].lower() + subj[1:]
        s = re.sub(r"\b(?:it|them|this|that)\b(?=\W*(?:immediately|asap|now)?\W*$)", subj, s, count=1, flags=re.I)
    return s


def _clean_title(sentence: str, deadline_phrase: str | None, status: str = "Pending") -> str:
    s = sentence.strip()
    s = LEAD_FILLER.sub("", s)
    s = re.sub(r"^\s*@\w+[,:]?\s*", "", s)
    prev_ctx = ""
    if ";" in s:                                           # keep the clause that carries the action
        clauses = [c.strip() for c in s.split(";")]
        keep = [c for c in clauses if TRIG_VERB.search(c) or ACTION_RE.match(c)]
        s = (keep[-1] if keep else clauses[-1])
        idx = clauses.index(s)
        prev_ctx = clauses[idx - 1] if idx > 0 else ""
    wm = WORKING_ON.search(s)
    pp = re.match(rf"^(?:{NAME}|he|she|they|we)\s+(?:has\s+|have\s+|had\s+)?(?:already\s+|just\s+)?(?P<pp>{PAST_VERBS})\s+(?P<rest>.+)$", s)
    m = re.match(r"^(?:the\s+)?(?P<obj>.+?)\s+(?:needs?|has|have|must|should)\s+(?:to\s+)?be\s+(?P<pp>\w+)\s*(?P<tail>.*)$", s, re.I)
    if wm and status == "In Progress":
        s = wm.group("what").strip()
        s = re.sub(r"^(?:on\s+)?(?:the\s+)?", "", s, flags=re.I)
    elif pp:
        s = f"{_base(pp.group('pp'))} {pp.group('rest')}"
    elif m and (m.group("pp").lower().endswith(("ed", "en")) or m.group("pp").lower() in PARTICIPLES):
        s = f"{_base(m.group('pp'))} the {m.group('obj')} {m.group('tail')}".strip()
    else:
        NCS = rf"(?-i:{NAME})"
        m1 = re.match(rf"^\s*(?:{NCS}(?:\s*(?:,|&|and)\s*{NCS})*\s*[,:\-]?\s*)?(?:(?:please|pls|can you|could you|will you|would you|i'll|i will|we'll|we need to|we should|"
                      rf"let's|let us|make sure(?: to| that)?|ensure(?: that)?|don't forget to|remember to|{MODALS}|and|also|then)\s+)*(?:please\s+)?(?P<rest>.+)$", s, re.I)
        if m1:
            rest = m1.group("rest")
            am = next((x for x in ACTION_RE.finditer(rest)
                       if not re.search(r"\b(?:the|a|an|this|that|our|my|your|their|its|his|her|new|old)\s+$", rest[:x.start()], re.I)), None)
            if am and am.start() < 25:
                s = rest[am.start():]
            elif am:
                s = rest
    if deadline_phrase:
        s = re.sub(rf"(?:\b(?:by|before|on|until|till|due|no later than|latest|for|at)\s+)?(?:the\s+)?(?:this\s+|next\s+|last\s+)?{re.escape(deadline_phrase)}\b(?:\s+(?:eod|morning|evening|afternoon|noon|latest))?", "", s, flags=re.I)
    s = re.sub(r"\s*[,;]?\s*\b(?:it'?s|this is|is)\s+(?:very\s+)?(?:urgent|asap|critical)\b", "", s, flags=re.I)
    s = re.sub(r"\s+as well\b|\s+too\b|\s*,?\s*\bwhenever\b|\s*,?\s*\basap\b|\s+(?:when you can|when possible|at some point|at your convenience|sometime|right now|immediately)\b|\s*,?\s*\bprobably\b.*$", "", s, flags=re.I)
    if "," in s:                                           # keep the clause that carries the action
        clauses = [c.strip() for c in s.split(",") if c.strip()]
        keep = [c for c in clauses if TRIG_VERB.search(c)] or [c for c in clauses if ACTION_RE.match(c) or ACTION_RE.match(re.sub(rf"^{NAME}\s+(?:please\s+)?", "", c))]
        if keep and len(keep[0].split()) >= 2:
            k = re.sub(rf"^(?:{NAME}\s+)?(?:please\s+|pls\s+)", "", keep[0])
            idx = clauses.index(keep[0])
            s = k
            prev_ctx = clauses[idx - 1] if idx > 0 else prev_ctx
        elif len(clauses[0].split()) >= 3 and ACTION_RE.search(clauses[0]):
            s = clauses[0]
    s = _resolve_pronoun(s, prev_ctx)
    s = re.sub(r"\s+(?:by|before|on|until|due|for)\s*$", "", s.strip(), flags=re.I)
    s = re.sub(r"\s{2,}", " ", s).strip(" ,.;:-!?\"'")
    s = re.sub(r"^(?:to\s+)", "", s, flags=re.I)
    return (s[:1].upper() + s[1:])[:90] if s else sentence.strip()[:90]


def _detect_status(s: str) -> str:
    if BLOCKED_RE.search(s):
        return "Blocked"
    if (DONE_RE.search(s) or DONE_SIMPLE.search(s)) and not re.search(r"\b(will|should|needs? to|must|please|has to|have to|not submitted|not done|not yet)\b", s, re.I):
        return "Done"
    if INPROG_RE.search(s):
        return "In Progress"
    return "Pending"


TRIG_VERB = re.compile(rf"\b(?:will|shall|should|must|needs? to|has to|have to|had better|going to|supposed to|please|pls|can you|could you|would you|will you|let's|let us|"
                       rf"i'll|we'll|i can|i'm going to|to|can|could|would)\s+(?:(?:also|then|please|kindly|just|still|all|not|definitely)\s+)*(?:{VERB_RE})\b", re.I)
LOOSE = re.compile(r"\b(make sure|ensure|don't forget|do not forget|remember to|follow[- ]up|take care of|take over|responsible for|owns|handle|action item|todo|to-do)\b", re.I)
PASSIVE = re.compile(r"\b(?:needs?|has|have|must|should)\s+(?:to\s+)?be\s+\w+(?:ed|en)\b|\bneeds? to be (?:sent|done|made|written|taken|given|built|held|paid)\b", re.I)


def _is_task(s: str, speaker: str | None, assignee: str | None, status: str) -> bool:
    low = s.lower().strip()
    if len(low.split()) < 3 or NOISE.match(s) or OPINION.match(s):
        return False
    is_q = s.rstrip().endswith("?")
    if is_q and not REQUEST_Q.search(s):
        return False
    if re.match(r"^\s*(when|where|why|how|what|did|does|do|is|are|was|were)\b", s, re.I) and is_q:
        return False
    if status == "Done":
        return True
    if status in ("In Progress", "Blocked") and (assignee or WORKING_ON.search(s)):
        return True
    if TRIG_VERB.search(s) or PASSIVE.search(s):
        return True
    if LOOSE.search(s) and ACTION_RE.search(s):
        return True
    if REQUEST_Q.search(s) and ACTION_RE.search(s):
        return True
    return bool(ACTION_RE.match(LEAD_FILLER.sub("", s)))          # imperative: "Send the report..."


def _units(text: str) -> list[tuple[str, str | None, set]]:
    """Split text into (sentence, speaker, known_names) units."""
    known: set[str] = set()
    units: list[tuple[str, str | None]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        hm = HEADER_LINE.match(line)
        if hm:
            known.update(_names_in(hm.group(2)))
            continue
        line = re.sub(r"^[\-\*•‣\d]+[.)]?\s+", "", line)
        speaker = None
        cm = CHAT_PREFIX.match(line)
        if cm and cm.group(1) not in STOP_NAMES:
            speaker, line = cm.group(1), cm.group(2)
            known.add(speaker)
        elif line.endswith(":") and len(line.split()) <= 5:
            continue
        parts = re.split(r"(?<=[.!?])\s+(?=[A-Z@\"'\[])", line)
        for p in parts:
            sub = re.split(rf"\s*(?:,\s*)?\b(?:and|then)\s+(?=(?:@?{NAME})\s+{MODALS}\b)", p)
            for q in sub:
                q = q.strip()
                if q:
                    units.append((q, speaker))
    return [(q, sp, known) for q, sp in units]


LABEL_PREFIX = re.compile(r"^\s*(?:nice to have|optional|low[- ]priority|high[- ]priority|urgent|todo|to-do|action(?: item)?|reminder|fyi|note|follow-up|p[0-3])\s*[:\-]\s*(?P<core>.+)$", re.I)
CONTINUATION = re.compile(r"^\s*(?:it|this|that|they|these|those|the client|the customer)\b", re.I)


def extract(text: str, today: date, source: str | None = None) -> list[dict]:
    source = source or detect_source(text)
    tasks: list[dict] = []
    for sentence, speaker, known in _units(text):
        lm = LABEL_PREFIX.match(sentence)
        core = lm.group("core") if lm else sentence
        if DEADLINE_ONLY.match(core) and tasks and tasks[-1]["deadline"] is None and not ACTION_RE.search(core):
            d, ph = find_deadline(core, today)
            if d:
                tasks[-1]["deadline"], tasks[-1]["deadline_text"] = iso(d), ph
                continue
        assignee, first_person = find_assignee(core, speaker)
        status = _detect_status(core)
        if not _is_task(core, speaker, assignee, status):
            # a follow-up sentence ("It is blocking the client demo, so please treat it as urgent.") adds context to the previous task
            if tasks and CONTINUATION.match(core) and len(core.split()) >= 4:
                tasks[-1]["description"] += " " + core.strip()
            continue
        d, ph = find_deadline(core, today)
        flags: list[str] = []
        all_d = find_all_deadlines(core, today)
        distinct = {x[1] for x in all_d}
        if len(distinct) >= 2 and not REVISION.search(core) and status != "Done":
            d = min(distinct)
            ph = " / ".join(x[2] for x in all_d)
            flags.append("DEADLINE_CONFLICT")
        title = _clean_title(core, ph.split(" / ")[0] if ph else None, status)
        if status == "Done" and d and d <= today:
            d, ph = None, None                       # a past date on a finished task is a completion date, not a deadline
        t = new_task(id=f"T{len(tasks) + 1}", title=title, description=sentence.strip(), assignee=assignee,
                     deadline=iso(d), deadline_text=ph, status=status, source=source, source_sentence=sentence.strip(), flags=flags)
        tasks.append(t)
    return tasks


def classify(tasks: list[dict]) -> None:
    for t in tasks:
        first = t["title"].split()[0].lower() if t["title"] else ""
        if first in VERB_CATEGORY and len(t["title"].split()) >= 3:
            t["category"] = VERB_CATEGORY[first]
            continue
        title = t["title"]
        best, best_n, best_pos = "General", 0, -1
        for cat in CAT_ORDER:
            hits = list(CAT_PATTERNS[cat].finditer(f"{title} {t['description']}"))
            n = len(hits)
            pos = max((h.start() for h in hits if h.start() < len(title)), default=-1)   # last keyword inside the title (head noun)
            if n > best_n or (n == best_n and n > 0 and pos > best_pos):
                best, best_n, best_pos = cat, n, pos
        t["category"] = best


def prioritise(tasks: list[dict], today: date) -> None:
    for t in tasks:
        d = date.fromisoformat(t["deadline"]) if t.get("deadline") else None
        score, label, reason = score_task(f"{t['title']} {t['description']}", d, today)
        if t["status"] == "Done":
            reason = "already done; " + reason
        t["score"], t["priority"], t["reason"], t["rubric_priority"] = score, label, reason, label


def plan_steps(tasks: list[dict]) -> None:
    for t in tasks:
        t["steps"] = default_steps(t["category"])
