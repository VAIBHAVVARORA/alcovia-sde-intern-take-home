"""Who is calling, and which students they may act for. The ONLY place this is decided.

Identity comes solely from the request envelope (caller_id + role); nothing in `args`
can widen it. Every tool that touches a student goes through `require_student`.
"""
import re
from dataclasses import dataclass

from .errors import ToolError, FORBIDDEN, NOT_FOUND, INVALID, CLARIFY

ROLES = ("teen", "parent", "coach")
_STUDENT_ID = re.compile(r"^ST\d{3}$")


@dataclass(frozen=True)
class Caller:
    caller_id: str
    role: str
    student_ids: frozenset  # students this caller may act for


def resolve_caller(store, caller_id, role) -> Caller:
    if not isinstance(caller_id, str) or not caller_id.strip():
        raise ToolError(INVALID, "caller_id is required.")
    if role not in ROLES:
        raise ToolError(INVALID, "role must be one of: teen, parent, coach.")
    if role == "teen":
        ok = caller_id in store.students
        ids = {caller_id}
    elif role == "parent":
        parent = store.parents.get(caller_id)
        ok = parent is not None
        # Require the link to hold on both sides of the data (it does today; belt and braces).
        ids = {sid for sid in (parent or {}).get("student_ids", [])
               if caller_id in store.students.get(sid, {}).get("parent_ids", [])}
    else:
        coach = store.coaches.get(caller_id)
        ok = coach is not None
        ids = {sid for sid in (coach or {}).get("student_ids", [])
               if store.students.get(sid, {}).get("coach_id") == caller_id}
    if not ok:
        raise ToolError(FORBIDDEN, "caller_id does not match an account with this role.")
    return Caller(caller_id, role, frozenset(ids))


def normalize_student_id(value) -> str:
    if not isinstance(value, str) or not _STUDENT_ID.match(value.strip().upper()):
        raise ToolError(INVALID, "student_id must look like 'ST001'.")
    return value.strip().upper()


def require_student(store, caller: Caller, value) -> dict:
    """Return the student record if the caller may act for them; otherwise raise."""
    if value is None:
        if len(caller.student_ids) > 1:
            raise ToolError(CLARIFY, "student_id is required and this caller can act for several "
                            "students. Ask which one is meant. Options: " + _options(store, caller))
        raise ToolError(INVALID, "student_id is required.")
    sid = normalize_student_id(value)
    if sid not in store.students:
        raise ToolError(NOT_FOUND, f"No student with id {sid}.")
    if sid not in caller.student_ids:
        raise ToolError(FORBIDDEN, "You do not have access to this student.")
    return store.students[sid]


def _options(store, caller: Caller) -> str:
    return "; ".join(f"{sid} ({store.students[sid]['name']})" for sid in sorted(caller.student_ids))
