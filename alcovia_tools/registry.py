"""Tool catalogue (what GET /tools serves to the model) and request dispatch.

Descriptions are written for the model that chooses tools: when to call, what to pass,
what each error code means. Keep them in sync with tools.py.
"""
from . import tools as t
from .access import resolve_caller
from .errors import ToolError, INVALID, NOT_FOUND

_STUDENT_ID = {"type": "string", "pattern": "^ST[0-9]{3}$",
               "description": "Student id such as 'ST001'. Get it from list_students; never guess it."}

_ERRORS = ("Errors: forbidden = caller may not act for this student (do not retry with other ids); "
           "not_found = id or data does not exist; invalid_request = bad argument or the action breaks "
           "a programme rule (the message says which; relay it, do not work around it); "
           "needs_clarification = ask the user and call again.")

TOOLS = [
    {"name": "list_students", "handler": t.list_students,
     "description": ("List the students the logged-in caller can act for: a teen sees themself, a parent "
                     "sees their linked children, a coach sees assigned students. Call this FIRST whenever "
                     "you need a student_id (e.g. the user says 'my daughter' or 'Aarav'). Optional `name` "
                     "filters by case-insensitive text; no match returns an empty list (it never reveals "
                     "students outside the caller's access). Returns student_id, name, grade, coach_id, status "
                     "(active or paused). " + _ERRORS),
     "input_schema": {"type": "object", "properties": {"name": {"type": "string",
                      "description": "Optional name or part of a name, e.g. 'aarav'."}}, "required": []}},
    {"name": "get_roadmap", "handler": t.get_roadmap,
     "description": ("Get a student's goals and milestones (status done / in_progress / not_started, with "
                     "due dates) and when the roadmap was last updated. Use for 'what's left on the roadmap?'. "
                     "If a newer progress log disagrees with a milestone's status, the response carries a "
                     "`warnings` list and `status_conflict` on that milestone: tell the user the sources "
                     "disagree instead of stating either as fact. not_found means the student has no roadmap "
                     "yet (new students); do not invent one. " + _ERRORS),
     "input_schema": {"type": "object", "properties": {"student_id": _STUDENT_ID}, "required": ["student_id"]}},
    {"name": "list_sessions", "handler": t.list_sessions,
     "description": ("List a student's mentor sessions sorted by start time (IST, +05:30). status='upcoming' = "
                     "scheduled sessions still to happen (use for 'when is the next session?'); 'past' = "
                     "sessions whose time has passed, excluding cancelled; omit status for everything "
                     "including cancelled ones. Each item has session_id (needed for reschedule_session), "
                     "mentor_name, start, duration_min, status, and a family-safe `summary`. A `status_note` "
                     "flags data oddities; mention it. Internal mentor notes are never returned. " + _ERRORS),
     "input_schema": {"type": "object", "properties": {"student_id": _STUDENT_ID,
                      "status": {"type": "string", "enum": ["upcoming", "past"],
                                 "description": "Omit to get all sessions."}},
                      "required": ["student_id"]}},
    {"name": "get_progress", "handler": t.get_progress,
     "description": ("Get dated progress-log entries for a student, earliest first, optionally limited to "
                     "an inclusive date range. Use for 'how is X doing?'. An empty `entries` list means nothing "
                     "was logged in that range; say so rather than summarising from other sources. "
                     "Dates are returned as YYYY-MM-DD. " + _ERRORS),
     "input_schema": {"type": "object", "properties": {"student_id": _STUDENT_ID,
                      "from": {"type": "string", "format": "date", "description": "Inclusive start, YYYY-MM-DD."},
                      "to": {"type": "string", "format": "date", "description": "Inclusive end, YYYY-MM-DD."}},
                      "required": ["student_id"]}},
    {"name": "search_faqs", "handler": t.search_faqs,
     "description": ("Search programme FAQs (sessions, rescheduling rules, refunds, workshops, payments, "
                     "support hours...). Use for policy questions; answer ONLY from the returned text and "
                     "quote its updated_at if it matters. Returns best match first; only current entries "
                     "(outdated versions of a policy are removed) and only entries this caller's role may see. "
                     "An empty result means the FAQ does not cover it: say so and offer escalate_to_coach. "
                     + _ERRORS),
     "input_schema": {"type": "object", "properties": {"query": {"type": "string",
                      "description": "The question in plain words, e.g. 'how long is a mentor session'."}},
                      "required": ["query"]}},
    {"name": "reschedule_session", "handler": t.reschedule_session,
     "description": ("ACTION: moves one upcoming mentor session to a new time. This really changes a family's "
                     "schedule, so only call it after the user has stated the exact new date and time and "
                     "confirmed. Rules enforced: session must be scheduled and still upcoming; at least 12 "
                     "hours' notice before its current start; max 3 reschedules per student per month; no "
                     "sessions 30 Dec - 3 Jan; no overlap with the student's or the mentor's other sessions; "
                     "paused students cannot reschedule. If it is refused, tell the user why; do not retry "
                     "with a different session or a manipulated time. Get session_id from list_sessions. "
                     + _ERRORS),
     "input_schema": {"type": "object", "properties": {
         "session_id": {"type": "string", "description": "e.g. 'S005', from list_sessions."},
         "new_datetime": {"type": "string", "format": "date-time",
                          "description": "ISO-8601 WITH offset, e.g. '2026-12-28T17:30:00+05:30'. "
                                         "Ask the user for the time and timezone if unclear."}},
         "required": ["session_id", "new_datetime"]}},
    {"name": "escalate_to_coach", "handler": t.escalate_to_coach,
     "description": ("ACTION: creates a task for the student's assigned coach (nothing is sent to anyone "
                     "directly). Use when the user needs a human: mentor change, a request you cannot or may "
                     "not do (e.g. a reschedule that broke a rule), a concern about wellbeing or progress, "
                     "billing questions. Tell the user a task was created, not that the issue is solved. "
                     "`summary` must stand alone for a coach who has not seen this chat: who, what was asked, "
                     "any constraints. " + _ERRORS),
     "input_schema": {"type": "object", "properties": {"student_id": _STUDENT_ID,
                      "reason": {"type": "string", "maxLength": 60,
                                 "description": "Short snake_case category, e.g. mentor_change, "
                                                "schedule_conflict, progress_concern, wellbeing, billing, other."},
                      "summary": {"type": "string", "maxLength": 2000,
                                  "description": "What the user asked and why, in a few sentences."}},
                      "required": ["student_id", "reason", "summary"]}},
    {"name": "log_feedback", "handler": t.log_feedback,
     "description": ("ACTION: records feedback or a complaint about the programme from the caller, for the "
                     "team to review. Use when the user wants to give feedback, not when they need something "
                     "fixed now (use escalate_to_coach for that). Store the user's own words. " + _ERRORS),
     "input_schema": {"type": "object", "properties": {"student_id": _STUDENT_ID,
                      "text": {"type": "string", "maxLength": 2000, "description": "The feedback, verbatim."}},
                      "required": ["student_id", "text"]}},
]
_BY_NAME = {tool["name"]: tool for tool in TOOLS}


def describe_tools() -> list:
    return [{k: v for k, v in tool.items() if k != "handler"} for tool in TOOLS]


def dispatch(store, name: str, body) -> dict:
    """Run one tool call and return the {ok, data|error} envelope. Never raises."""
    try:
        tool = _BY_NAME.get(name)
        if tool is None:
            raise ToolError(NOT_FOUND, f"Unknown tool '{name}'.")
        if not isinstance(body, dict):
            raise ToolError(INVALID, "Request body must be a JSON object.")
        args = body.get("args", {})
        if args is None:
            args = {}
        if not isinstance(args, dict):
            raise ToolError(INVALID, "'args' must be an object.")
        with store.lock:
            caller = resolve_caller(store, body.get("caller_id"), body.get("role"))
            return {"ok": True, "data": tool["handler"](store, caller, args)}
    except ToolError as e:
        return {"ok": False, "error": {"code": e.code, "message": e.message}}
    except Exception:  # a bug must never leak internals or look like data
        return {"ok": False, "error": {"code": INVALID, "message": "The request could not be processed."}}
