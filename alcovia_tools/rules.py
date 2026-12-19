"""Programme policy, in one place. Sources are the FAQ entries named in each comment.

The FAQ file holds two conflicting versions of the reschedule policy (F002 from 2025-08
and F017 from 2026-09). The newer one (F017) is the one enforced here.
"""
from datetime import timedelta

RESCHEDULE_MIN_NOTICE = timedelta(hours=12)   # F017 (F002's 24h is superseded)
RESCHEDULE_MAX_PER_MONTH = 3                  # F017 (F002's 2 is superseded)
BREAK_START = (12, 30)                        # F016: no sessions 30 Dec - 3 Jan
BREAK_END = (1, 3)

MAX_TEXT_LEN = 2000
MAX_REASON_LEN = 60


def in_winter_break(d) -> bool:
    md = (d.month, d.day)
    return md >= BREAK_START or md <= BREAK_END
