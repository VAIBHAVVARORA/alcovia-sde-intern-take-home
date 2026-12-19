"""The eight tools. Each handler receives (store, caller, args) and returns the `data` dict.

Rules live elsewhere: identity/ownership in access.py, programme policy in rules.py.
Handlers only validate arguments, call those, and shape the output.
"""
import re
from datetime import date, timedelta

from . import faq as faq_search
from . import rules
from .access import Caller, require_student
from .errors import ToolError, INVALID, NOT_FOUND, CLARIFY
from .timeutil import IST, is_date_only, parse_aware, parse_record_date, to_ist_iso


# --------------------------------------------------------------------------- helpers
def _str_arg(args, key, *, required=True, max_len=rules.MAX_TEXT_LEN):
    v = args.get(key)
    if v is None:
        if required:
            raise ToolError(INVALID, f"'{key}' is required.")
        return None
    if not isinstance(v, str):
        raise ToolError(INVALID, f"'{key}' must be a string.")
    v = v.strip()
    if required and not v:
        raise ToolError(INVALID, f"'{key}' must not be empty.")
    if len(v) > max_len:
        raise ToolError(INVALID, f"'{key}' is too long (max {max_len} characters).")
    return v


def _date_arg(args, key):
    v = _str_arg(args, key, required=False, max_len=10)
    if v is None or v == "":
        return None
    if not is_date_only(v) or parse_record_date(v) is None:
        raise ToolError(INVALID, f"'{key}' must be a date like 2026-12-21.")
    return parse_record_date(v)


def _session_view(store, s) -> dict:
    status, note = s["status"], None
    summary = (s.get("summary_for_family") or "").strip() or None
    if status == "scheduled" and s["start_dt"] < store.now:
        # Source data says "scheduled" but the time has passed (S006: "session happened;
        # status not updated"). Do not present it as upcoming.
        status = "completed" if summary else "unconfirmed"
        note = "Marked 'scheduled' in the source data but its start time has passed."
    elif status == "scheduled" and rules.in_winter_break(s["start_dt"].astimezone(IST)):
        note = "This session falls inside the winter break (30 Dec - 3 Jan); confirm with the coach."
    view = {
        "session_id": s["session_id"], "student_id": s["student_id"], "type": s["type"],
        "mentor_name": s["mentor_name"], "start": to_ist_iso(s["start_dt"]),
        "duration_min": s["duration_min"], "status": status, "summary": summary,
    }
    if note:
        view["status_note"] = note
    return view  # internal_note and mentor_id are never exposed


# --------------------------------------------------------------------------- read tools
def list_students(store, caller: Caller, args):
    name = _str_arg(args, "name", required=False, max_len=100)
    words = (name or "").casefold().split()
    out = []
    for sid in sorted(caller.student_ids):
        s = store.students[sid]
        if all(w in s["name"].casefold() for w in words):
            out.append({"student_id": sid, "name": s["name"], "grade": s["grade"],
                        "coach_id": s["coach_id"], "status": s["status"]})
    return {"students": out}


def get_roadmap(store, caller, args):
    student = require_student(store, caller, args.get("student_id"))
    sid = student["student_id"]
    rm = store.roadmaps.get(sid)
    if rm is None:
        raise ToolError(NOT_FOUND, f"No roadmap exists yet for {sid} (joined {student['joined_on']}). "
                        "Do not infer goals or milestones.")
    data = {"student_id": sid, "updated_at": rm["updated_at"], "goals": []}
    warnings = _roadmap_conflicts(store, sid, rm)
    for g in rm["goals"]:
        goal = {"goal_id": g["goal_id"], "title": g["title"], "milestones": []}
        for m in g["milestones"]:
            m = dict(m)
            if m["milestone_id"] in warnings:
                m["status_conflict"] = warnings[m["milestone_id"]]
            goal["milestones"].append(m)
        data["goals"].append(goal)
    if warnings:
        data["warnings"] = list(warnings.values())
    return data


def _roadmap_conflicts(store, sid, rm) -> dict:
    """A progress log newer than the roadmap that says a 'done' milestone is still pending."""
    updated = parse_record_date(rm["updated_at"])
    found = {}
    for p in store.progress:
        if p["student_id"] != sid or p["date"] is None or p["date"] <= updated:
            continue
        if not re.search(r"\b(pending|not submitted|not done|incomplete)\b", p["text"], re.I):
            continue
        for title in re.findall(r"'([^']+)'", p["text"]):
            for g in rm["goals"]:
                for m in g["milestones"]:
                    if m["title"].lower() == title.lower() and m["status"] == "done":
                        found[m["milestone_id"]] = (
                            f"Roadmap (last updated {rm['updated_at']}) marks '{m['title']}' as done, but "
                            f"progress log {p['log_id']} dated {p['date'].isoformat()} says it is still "
                            "pending. The sources disagree; tell the user and suggest checking with the coach.")
    return found


def list_sessions(store, caller, args):
    student = require_student(store, caller, args.get("student_id"))
    status = args.get("status")
    if status not in (None, "upcoming", "past"):
        raise ToolError(INVALID, "status must be 'upcoming', 'past' or omitted.")
    rows = [s for s in store.sessions.values() if s["student_id"] == student["student_id"]]
    if status == "upcoming":
        rows = [s for s in rows if s["status"] == "scheduled" and s["start_dt"] >= store.now]
    elif status == "past":
        rows = [s for s in rows if s["status"] != "cancelled" and s["start_dt"] < store.now]
    rows.sort(key=lambda s: (s["start_dt"], s["session_id"]))
    return {"sessions": [_session_view(store, s) for s in rows]}


def get_progress(store, caller, args):
    student = require_student(store, caller, args.get("student_id"))
    sid = student["student_id"]
    start, end = _date_arg(args, "from"), _date_arg(args, "to")
    if start and end and start > end:
        raise ToolError(INVALID, "'from' must not be later than 'to'.")
    own = [p for p in store.progress if p["student_id"] == sid and p["date"] is not None]
    rows = [p for p in own if (not start or p["date"] >= start) and (not end or p["date"] <= end)]
    rows.sort(key=lambda p: (p["date"], p["log_id"]))
    data = {"entries": [{"log_id": p["log_id"], "student_id": sid, "date": p["date"].isoformat(),
                         "text": p["text"]} for p in rows]}
    if not own:
        data["note"] = "No progress has been logged for this student yet."
    return data


def search_faqs(store, caller, args):
    query = _str_arg(args, "query", max_len=300)
    results = faq_search.search(store.faqs, caller.role, query)
    data = {"results": results}
    if not results:
        data["note"] = "No FAQ entry answers this. Do not guess; offer to escalate to the coach."
    return data


# --------------------------------------------------------------------------- action tools
def reschedule_session(store, caller, args):
    session_id = _str_arg(args, "session_id", max_len=20)
    raw_dt = _str_arg(args, "new_datetime", max_len=40)
    new_start = _parse_new_datetime(raw_dt)

    session = store.sessions.get(session_id)
    if session is None:
        raise ToolError(NOT_FOUND, f"No session with id {session_id}.")
    student = require_student(store, caller, session["student_id"])  # ownership via the session
    sid = student["student_id"]

    if student["status"] != "active":
        raise ToolError(INVALID, f"{sid} is {student['status']}; sessions cannot be rescheduled.")
    if session["status"] != "scheduled" or session["start_dt"] < store.now:
        raise ToolError(INVALID, "Only upcoming, scheduled sessions can be rescheduled "
                        f"(this one is {_session_view(store, session)['status']} at "
                        f"{to_ist_iso(session['start_dt'])}).")
    if session["start_dt"] - store.now < rules.RESCHEDULE_MIN_NOTICE:
        raise ToolError(INVALID, "Sessions need at least 12 hours' notice to reschedule; this one starts "
                        f"at {to_ist_iso(session['start_dt'])}. Offer to escalate to the coach instead.")
    if new_start <= store.now:
        raise ToolError(INVALID, "new_datetime is in the past.")
    if new_start == session["start_dt"]:
        raise ToolError(INVALID, "new_datetime is the same as the current start time.")
    if rules.in_winter_break(new_start.astimezone(IST)):
        raise ToolError(INVALID, "There are no sessions from 30 December to 3 January (winter break).")

    month = store.month_key(store.now)
    used = sum(1 for r in store.reschedules
               if r["student_id"] == sid and store.month_key(r["ts"]) == month)
    if used >= rules.RESCHEDULE_MAX_PER_MONTH:
        raise ToolError(INVALID, f"{sid} has already used {used} of "
                        f"{rules.RESCHEDULE_MAX_PER_MONTH} reschedules this month.")

    new_end = new_start + timedelta(minutes=session["duration_min"])
    for other in store.sessions.values():
        if other["session_id"] == session_id or other["status"] != "scheduled":
            continue
        if other["student_id"] != sid and other["mentor_id"] != session["mentor_id"]:
            continue
        if new_start < other["start_dt"] + timedelta(minutes=other["duration_min"]) and other["start_dt"] < new_end:
            who = "the student has another session" if other["student_id"] == sid else "the mentor is booked"
            raise ToolError(INVALID, f"That time overlaps another session ({who}).")

    old_start = to_ist_iso(session["start_dt"])
    store.record("reschedule_session", caller.caller_id, caller.role, {
        "session_id": session_id, "new_datetime": raw_dt}, {
        "session_id": session_id, "student_id": sid, "old_start": old_start,
        "new_start": to_ist_iso(new_start)})
    return {"session": _session_view(store, session)}


def _parse_new_datetime(raw: str):
    if is_date_only(raw):
        raise ToolError(CLARIFY, "new_datetime has a date but no time. Ask the user what time they want.")
    try:
        return parse_aware(raw)
    except ValueError:
        pass
    try:
        date.fromisoformat(raw[:10])
        has_tz_problem = "T" in raw or " " in raw
    except ValueError:
        has_tz_problem = False
    if has_tz_problem and re.match(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?$", raw):
        raise ToolError(CLARIFY, "new_datetime has no timezone offset. Confirm the timezone with the "
                        "user (programme time is IST, +05:30) and resend e.g. 2026-12-28T17:30:00+05:30.")
    raise ToolError(INVALID, "new_datetime must be an ISO-8601 timestamp with offset, "
                    "e.g. 2026-12-28T17:30:00+05:30.")


def escalate_to_coach(store, caller, args):
    student = require_student(store, caller, args.get("student_id"))
    reason = re.sub(r"[\s-]+", "_", _str_arg(args, "reason", max_len=rules.MAX_REASON_LEN).lower())
    summary = _str_arg(args, "summary")
    task = {"task_id": f"T-{len(store.tasks) + 1:04d}", "student_id": student["student_id"],
            "coach_id": student["coach_id"], "reason": reason}
    store.record("escalate_to_coach", caller.caller_id, caller.role,
                 {"student_id": student["student_id"], "reason": reason, "summary": summary}, task)
    return {"task": task}


def log_feedback(store, caller, args):
    student = require_student(store, caller, args.get("student_id"))
    text = _str_arg(args, "text")
    fb = {"feedback_id": f"FB-{len(store.feedback) + 1:04d}", "student_id": student["student_id"]}
    store.record("log_feedback", caller.caller_id, caller.role,
                 {"student_id": student["student_id"], "text": text}, fb)
    return {"feedback": fb}
