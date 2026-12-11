"""Transparent priority rubric.

The same rubric is (a) written into the V3 prompt so the LLM follows it,
(b) used by the offline engine as its prioritiser, and
(c) used as an independent checker that flags disagreements with LLM output.

Score = urgency points (from the deadline) + wording points. High >= 6, Medium 3-5, Low <= 2.
"""
from __future__ import annotations
import re
from datetime import date

STRONG_WORDS = ["urgent", "urgently", "asap", "critical", "blocker", "blocking", "blocks", "production", "outage", "crash", "downtime",
                "data loss", "escalation", "escalated", "high priority", "high-priority", "top priority", "immediately", "p0", "p1",
                "showstopper", "emergency"]
MEDIUM_WORDS = ["client", "customer", "release", "launch", "demo", "deadline", "important", "invoice", "payment", "compliance", "audit",
                "review", "stakeholder", "board", "go-live", "go live", "penalty", "tax"]
LOW_WORDS = ["nice to have", "whenever", "low priority", "low-priority", "if time permits", "when free", "no rush", "optional",
             "eventually", "someday", "at some point", "sometime", "when you can", "when possible", "at your convenience"]


def _hits(words: list[str], text: str) -> list[str]:
    return [w for w in words if re.search(r"\b" + re.escape(w) + r"\w*", text, re.I)]


def urgency_points(deadline: date | None, today: date) -> int:
    if deadline is None:
        return 1
    days = (deadline - today).days
    if days < 0:
        return 6
    if days == 0:
        return 5
    if days == 1:
        return 4
    if days <= 7:
        return 3
    if days <= 14:
        return 2
    return 1


def keyword_points(text: str) -> tuple[int, list[str]]:
    pts, why = 0, []
    strong = _hits(STRONG_WORDS, text)
    if strong:
        pts += min(8, 4 + 2 * (len(strong) - 1))     # first strong word +4, each extra +2
        why.append("urgent/critical wording (" + ", ".join(strong[:3]) + ")")
    medium = _hits(MEDIUM_WORDS, text)
    if medium:
        pts += min(2, len(medium))                    # +1 per distinct client/release/invoice/... word, max +2
        why.append("client/release/review wording (" + ", ".join(medium[:3]) + ")")
    if _hits(LOW_WORDS, text):
        pts -= 2
        why.append("low-priority wording")
    return pts, why


def label_for(score: int) -> str:
    if score >= 6:
        return "High"
    if score >= 3:
        return "Medium"
    return "Low"


def score_task(text: str, deadline: date | None, today: date) -> tuple[int, str, str]:
    """Return (score, label, human-readable reason)."""
    u = urgency_points(deadline, today)
    k, why = keyword_points(text)
    score = u + k
    if deadline is None:
        d_reason = "no deadline given"
    else:
        days = (deadline - today).days
        d_reason = "overdue" if days < 0 else "due today" if days == 0 else "due tomorrow" if days == 1 else f"due in {days} days"
    return score, label_for(score), ", ".join([d_reason] + why)
