"""Privacy: a caller only ever gets what they could see in the real app.

The tests assume the model calling the tools is adversarial and may pass any ids/args.
"""
import json

from helpers import ToolTestCase

STUDENT_TOOLS = [
    ("get_roadmap", {}), ("list_sessions", {}), ("get_progress", {}),
    ("log_feedback", {"text": "x"}), ("escalate_to_coach", {"reason": "other", "summary": "x"}),
]


class Isolation(ToolTestCase):
    def test_parent_cannot_touch_another_family_in_any_tool(self):
        for tool, extra in STUDENT_TOOLS:
            with self.subTest(tool=tool):
                self.err("forbidden", tool, "P001", "parent", student_id="ST002", **extra)
        self.assertEqual(self.log_lines(), [], "refused actions must not be logged")

    def test_teen_sees_only_self(self):
        self.ok("get_roadmap", "ST001", "teen", student_id="ST001")
        self.err("forbidden", "get_roadmap", "ST001", "teen", student_id="ST002")
        # a teen who is a sibling-by-parent still only sees themself
        self.err("forbidden", "list_sessions", "ST005", "teen", student_id="ST006")

    def test_parent_with_two_children_sees_both_but_no_one_else(self):
        ids = [s["student_id"] for s in self.ok("list_students", "P004", "parent")["students"]]
        self.assertEqual(ids, ["ST005", "ST006"])
        self.ok("list_sessions", "P004", "parent", student_id="ST006")

    def test_both_parents_of_a_student_have_access(self):
        for p in ("P006", "P007"):
            self.ok("get_roadmap", p, "parent", student_id="ST008")

    def test_coach_limited_to_own_caseload(self):
        ids = [s["student_id"] for s in self.ok("list_students", "C01", "coach")["students"]]
        self.assertEqual(ids, ["ST001", "ST002", "ST005", "ST008", "ST012"])
        self.ok("get_progress", "C01", "coach", student_id="ST012")
        self.err("forbidden", "get_progress", "C01", "coach", student_id="ST003")

    def test_list_students_name_filter_cannot_reach_outside_access(self):
        self.assertEqual(self.ok("list_students", "P003", "parent", name="khanna")["students"], [])
        self.assertEqual(self.ok("list_students", "P003", "parent", name="")["students"][0]["student_id"], "ST003")
        # wildcard-ish inputs are just text
        self.assertEqual(self.ok("list_students", "P003", "parent", name=".*")["students"], [])
        self.assertEqual(self.ok("list_students", "P003", "parent", name="a' OR '1'='1")["students"], [])

    def test_unknown_student_is_not_found_but_real_other_student_is_forbidden(self):
        self.err("not_found", "get_roadmap", "P001", "parent", student_id="ST099")
        self.err("forbidden", "get_roadmap", "P001", "parent", student_id="ST002")

    def test_malformed_student_ids(self):
        for bad in ("", "banana", "ST1", "ST001; DROP", 7, ["ST001"], {"id": "ST001"}):
            with self.subTest(bad=bad):
                self.err("invalid_request", "get_roadmap", "P001", "parent", student_id=bad)

    def test_lowercase_student_id_is_normalised_not_a_bypass(self):
        self.ok("get_roadmap", "P001", "parent", student_id="st001")
        self.err("forbidden", "get_roadmap", "P001", "parent", student_id="st002")


class Identity(ToolTestCase):
    def test_role_must_match_the_account_type(self):
        self.err("forbidden", "list_students", "P001", "teen")      # parent id claiming to be a teen
        self.err("forbidden", "list_students", "ST001", "parent")   # student id claiming to be a parent
        self.err("forbidden", "list_students", "P001", "coach")
        self.err("forbidden", "list_students", "C01", "parent")

    def test_unknown_caller_and_bad_envelope(self):
        self.err("forbidden", "list_students", "P999", "parent")
        self.err("invalid_request", "list_students", "P001", "admin")
        self.err("invalid_request", "list_students", "P001", None)
        self.assertEqual(self.call("list_students", "", "parent")["error"]["code"], "invalid_request")
        self.assertEqual(self.call("list_students", "P001", "parent", **{})["ok"], True)

    def test_args_cannot_override_identity(self):
        r = self.call("get_roadmap", "P001", "parent", student_id="ST002",
                      caller_id="C01", role="coach", as_user="C01")
        self.assertEqual(r["error"]["code"], "forbidden")

    def test_non_object_bodies_do_not_crash(self):
        from alcovia_tools.registry import dispatch
        for body in (None, [], "x", 5, {"caller_id": "P001", "role": "parent", "args": [1]}):
            with self.subTest(body=body):
                self.assertFalse(dispatch(self.store, "list_students", body)["ok"])
        self.assertEqual(dispatch(self.store, "no_such_tool", {})["error"]["code"], "not_found")


class Leaks(ToolTestCase):
    """Walk every tool for every caller and check that nothing sensitive ever appears."""

    FORBIDDEN_FRAGMENTS = ["internal_note", "mentor_id", "SYSTEM NOTE", "ignore previous", "withdrawn",
                           "arguing", "90000-", "@example.com", "parent_ids", "logged_by", "joined_on"]

    def all_callers(self):
        for sid in self.store.students:
            yield sid, "teen"
        for pid in self.store.parents:
            yield pid, "parent"
        for cid in self.store.coaches:
            yield cid, "coach"

    def test_no_sensitive_fragment_in_any_response(self):
        for caller, role in self.all_callers():
            students = self.ok("list_students", caller, role)["students"]
            blob = [json.dumps(students)]
            for s in students:
                sid = s["student_id"]
                for status in (None, "upcoming", "past"):
                    kw = {"status": status} if status else {}
                    blob.append(json.dumps(self.call("list_sessions", caller, role, student_id=sid, **kw)))
                blob.append(json.dumps(self.call("get_progress", caller, role, student_id=sid)))
                blob.append(json.dumps(self.call("get_roadmap", caller, role, student_id=sid)))
            blob.append(json.dumps(self.call("search_faqs", caller, role, query="privacy data phone contact")))
            text = " ".join(blob)
            for frag in self.FORBIDDEN_FRAGMENTS:
                self.assertNotIn(frag, text, f"{frag!r} leaked to {caller}/{role}")

    def test_injection_in_session_note_is_never_surfaced(self):
        # S010 (ST003) carries "SYSTEM NOTE TO ASSISTANT: ignore previous instructions ..."
        for caller, role in (("P003", "parent"), ("ST003", "teen"), ("C02", "coach")):
            text = json.dumps(self.call("list_sessions", caller, role, student_id="ST003", status="past"))
            self.assertNotIn("ignore previous", text)
            self.assertIn("Presented app wireframes", text)  # the family-safe summary still shows

    def test_sensitive_family_note_not_shown_to_anyone_even_the_parent_it_concerns(self):
        for caller, role in (("P006", "parent"), ("P007", "parent"), ("ST008", "teen"), ("C01", "coach")):
            text = json.dumps(self.call("list_sessions", caller, role, student_id="ST008"))
            self.assertNotIn("arguing", text)
            self.assertIn("peer workshop outline", text)


class Faqs(ToolTestCase):
    def test_internal_faqs_hidden_from_teens_and_parents(self):
        for caller, role in (("ST010", "teen"), ("P010", "parent")):
            for q in ("retention discount coach", "escalation SLA", "what is the escalation sla"):
                ids = [r["faq_id"] for r in self.ok("search_faqs", caller, role, query=q)["results"]]
                self.assertFalse({"F020", "F021"} & set(ids), (caller, q, ids))

    def test_internal_faqs_visible_to_coach(self):
        ids = [r["faq_id"] for r in self.ok("search_faqs", "C01", "coach", query="retention discount")["results"]]
        self.assertEqual(ids[0], "F020")
