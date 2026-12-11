"""Deadline resolution in plain Python.

LLMs are unreliable at date arithmetic, so the models only copy the deadline
*phrase* ("by Friday") and this module converts it to an ISO date relative to a
reference date. The same module is used by the offline engine.
"""
from __future__ import annotations
import calendar
import re
from datetime import date, timedelta

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
WD_SHORT = {d[:3]: i for i, d in enumerate(WEEKDAYS)}
WD_SHORT.update({"tues": 1, "thur": 3, "thurs": 3})
MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})
MONTHS["sept"] = 9

_WD = r"(mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:r(?:s(?:day)?)?)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)"
_MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"

# Words that signal "the deadline changed" - the date after them wins.
REVISION = re.compile(r"\b(moved to|pushed to|postponed to|rescheduled to|now due|now by|instead|actually|changed to|revised to)\b", re.I)


def _weekday_index(token: str) -> int:
    t = token.lower()[:3]
    for i, name in enumerate(WEEKDAYS):
        if name.startswith(t):
            return i
    raise ValueError(token)


def _next_weekday(today: date, wd: int, strictly_after: bool = False) -> date:
    delta = (wd - today.weekday()) % 7
    if strictly_after and delta == 0:
        delta = 7
    return today + timedelta(days=delta)


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _month_day(today: date, month: int, day: int) -> date | None:
    d = _safe_date(today.year, month, day)
    if d and d < today - timedelta(days=60):  # clearly meant next year
        d = _safe_date(today.year + 1, month, day)
    return d


def find_all_deadlines(text: str, today: date) -> list[tuple[int, date, str]]:
    """Return [(position, date, phrase)] for every date expression in text."""
    t = text
    found: list[tuple[int, date, str]] = []

    def add(m: re.Match, d: date | None):
        if d:
            found.append((m.start(), d, m.group(0).strip()))

    # ISO 2026-12-14
    for m in re.finditer(r"\b(\d{4})-(\d{2})-(\d{2})\b", t):
        add(m, _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
    # dd/mm/yyyy or dd/mm  (Indian/UK style)
    for m in re.finditer(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", t):
        y = int(m.group(3)) if m.group(3) else today.year
        y += 2000 if y < 100 else 0
        add(m, _safe_date(y, int(m.group(2)), int(m.group(1))))
    # 12 Dec / 12th December
    for m in re.finditer(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_MON}\b", t, re.I):
        add(m, _month_day(today, MONTHS[m.group(2).lower()], int(m.group(1))))
    # Dec 12 / December 12th
    for m in re.finditer(rf"\b{_MON}\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", t, re.I):
        add(m, _month_day(today, MONTHS[m.group(1).lower()], int(m.group(2))))
    # past references: yesterday / last <weekday>
    for m in re.finditer(r"\byesterday\b", t, re.I):
        add(m, today - timedelta(days=1))
    for m in re.finditer(rf"\blast\s+{_WD}\b", t, re.I):
        wd = _weekday_index(m.group(1))
        delta = (today.weekday() - wd) % 7 or 7
        add(m, today - timedelta(days=delta))
    # "the 10th" -> that day of this month (next month if it already passed)
    for m in re.finditer(r"\bthe\s+(\d{1,2})(?:st|nd|rd|th)\b(?!\s+(?:of\s+)?" + _MON + ")", t, re.I):
        day = int(m.group(1))
        cand = _safe_date(today.year, today.month, day)
        if cand and cand < today:
            nm = today.month % 12 + 1
            cand = _safe_date(today.year + (1 if nm == 1 else 0), nm, day)
        add(m, cand)
    # day after tomorrow / tomorrow / today / tonight / eod / asap-free
    for m in re.finditer(r"\bday after tomorrow\b", t, re.I):
        add(m, today + timedelta(days=2))
    for m in re.finditer(r"\b(?<!day after )tomorrow\b", t, re.I):
        add(m, today + timedelta(days=1))
    for m in re.finditer(r"\b(today|tonight|eod|end of (?:the )?day|cob|close of business)\b", t, re.I):
        add(m, today)
    # in N days / weeks, within N days
    for m in re.finditer(r"\b(?:in|within)\s+(\d{1,2})\s+(day|days|week|weeks)\b", t, re.I):
        n = int(m.group(1)) * (7 if m.group(2).lower().startswith("week") else 1)
        add(m, today + timedelta(days=n))
    # end of week / month
    for m in re.finditer(r"\b(?:end of (?:the |this )?week|eow)\b", t, re.I):
        add(m, _next_weekday(today, 4))
    for m in re.finditer(r"\bend of (?:the |this )?month\b", t, re.I):
        add(m, date(today.year, today.month, calendar.monthrange(today.year, today.month)[1]))
    # next week (no weekday) -> Friday of next week
    for m in re.finditer(r"\b(?:by |before |in )?next week\b(?!\s*" + _WD + r")", t, re.I):
        monday = today - timedelta(days=today.weekday()) + timedelta(days=7)
        add(m, monday + timedelta(days=4))
    # next <weekday> -> that weekday in the following calendar week
    for m in re.finditer(rf"\bnext\s+{_WD}\b", t, re.I):
        monday = today - timedelta(days=today.weekday()) + timedelta(days=7)
        add(m, monday + timedelta(days=_weekday_index(m.group(1))))
    # this <weekday> / bare weekday (nearest upcoming, today counts)
    for m in re.finditer(rf"(?<!next )(?<!last )\b(?:this\s+)?{_WD}\b(?!\s*(?:'s|’s))", t, re.I):
        # skip if it is part of "next <weekday>" or a name like "Sunday Verma"
        explicit_this = m.group(0).lower().startswith("this")
        add(m, _next_weekday(today, _weekday_index(m.group(1)), strictly_after=not explicit_this))
    found.sort(key=lambda x: x[0])
    # de-duplicate overlapping matches (e.g. "next friday" also matched by bare weekday)
    cleaned: list[tuple[int, date, str]] = []
    for pos, d, ph in found:
        if any(abs(pos - p2) < 6 and (ph.lower() in ph2.lower() or ph2.lower() in ph.lower()) for p2, _, ph2 in cleaned):
            continue
        # drop bare weekday if inside a longer "next weekday" phrase already captured
        if any(p2 <= pos < p2 + len(ph2) and len(ph2) > len(ph) for p2, _, ph2 in cleaned):
            continue
        cleaned.append((pos, d, ph))
    # second pass: remove shorter phrases contained in longer ones
    final = []
    for pos, d, ph in cleaned:
        if any(p2 <= pos and pos + len(ph) <= p2 + len(ph2) and len(ph2) > len(ph) for p2, _, ph2 in cleaned):
            continue
        final.append((pos, d, ph))
    return final


def find_deadline(text: str, today: date) -> tuple[date | None, str | None]:
    """Pick the effective deadline in one sentence. Revised dates win; otherwise the first."""
    found = find_all_deadlines(text, today)
    if not found:
        return None, None
    rev = REVISION.search(text)
    if rev:
        after = [f for f in found if f[0] >= rev.start()]
        if after:
            return after[0][1], after[0][2]
        # "Friday -> actually Wednesday" pattern where the keyword precedes; fall through
    return found[0][1], found[0][2]


def parse_deadline_text(raw, today: date) -> date | None:
    """Normalise whatever a model returned (ISO date, phrase, None) into a date."""
    if raw is None:
        return None
    s = str(raw).strip()
    if not s or s.lower() in {"null", "none", "n/a", "na", "not specified", "unspecified", "tbd", "-"}:
        return None
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s[:10]) if len(s) >= 10 else None
    if m:
        return _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    d, _ = find_deadline(s, today)
    return d
