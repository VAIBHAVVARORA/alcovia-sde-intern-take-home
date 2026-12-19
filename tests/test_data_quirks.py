"""Each test pins down one thing found by reading the data (see README)."""
from helpers import ToolTestCase


def sessions(t, caller, role, sid, status=None):
    kw = {"status": status} if status else {}
    return t.ok("list_sessions", caller, role, student_id=sid, **kw)["sessions"]


class Sessions(ToolTestCase):
    def test_duplicate_row_s057_is_collapsed(self):
        ids = [s["session_id"] for s in sessions(self, "P012", "parent", "ST012")]
        self.assertEqual(ids.count("S057"), 1)
        self.assertEqual(ids, ["S058", "S059", "S057", "S060"])  # sorted by start

    def test_utc_times_are_normalised_to_ist_and_classified_against_now(self):
        # S007 is stored as 06:00Z = 11:30 IST today, after now (10:00 IST) -> upcoming
        up = sessions(self, "P008", "parent", "ST007", "upcoming")
        self.assertEqual([s["session_id"] for s in up], ["S007", "S040"])
        self.assertEqual(up[0]["start"], "2026-12-21T11:30:00+05:30")
        # S008 is 12:30Z = 18:00 IST yesterday -> past
        past = sessions(self, "P010", "parent", "ST010", "past")
        self.assertEqual(past[-1]["session_id"], "S008")
        self.assertEqual(past[-1]["start"], "2026-12-20T18:00:00+05:30")

    def test_past_session_still_marked_scheduled_is_not_upcoming(self):
        # S006: start 15 Dec, status 'scheduled', note says it happened
        self.assertNotIn("S006", [s["session_id"] for s in sessions(self, "P002", "parent", "ST002", "upcoming")])
        past = {s["session_id"]: s for s in sessions(self, "P002", "parent", "ST002", "past")}
        self.assertEqual(past["S006"]["status"], "completed")
        self.assertIn("status_note", past["S006"])

    def test_cancelled_session_is_neither_upcoming_nor_past_but_appears_in_all(self):
        self.assertNotIn("S009", [s["session_id"] for s in sessions(self, "P005", "parent", "ST004", "upcoming")])
        self.assertNotIn("S009", [s["session_id"] for s in sessions(self, "P005", "parent", "ST004", "past")])
        allrows = {s["session_id"]: s for s in sessions(self, "P005", "parent", "ST004")}
        self.assertEqual(allrows["S009"]["status"], "cancelled")

    def test_null_summary_fields_become_null(self):
        s = {x["session_id"]: x for x in sessions(self, "P009", "parent", "ST009")}["S011"]
        self.assertIsNone(s["summary"])

    def test_empty_status_means_all_and_bad_status_rejected(self):
        self.assertEqual(len(sessions(self, "P001", "parent", "ST001")), 5)
        self.err("invalid_request", "list_sessions", "P001", "parent", student_id="ST001", status="done")

    def test_session_inside_winter_break_is_flagged_not_hidden(self):
        s = sessions(self, "P015", "parent", "ST015", "upcoming")
        self.assertEqual([x["session_id"] for x in s], ["S068"])
        self.assertIn("winter break", s[0]["status_note"])

    def test_results_are_sorted_by_start(self):
        for sid, pid in (("ST002", "P002"), ("ST003", "P003"), ("ST014", "P014")):
            starts = [s["start"] for s in sessions(self, pid, "parent", sid)]
            self.assertEqual(starts, sorted(starts))


class Students(ToolTestCase):
    def test_name_is_cleaned(self):
        s = self.ok("list_students", "P011", "parent")["students"][0]
        self.assertEqual(s["name"], "Aarav Khanna")
        self.assertEqual(self.ok("list_students", "P014", "parent")["students"][0]["name"], "Kiara D'Souza")

    def test_name_filter_is_case_insensitive_and_finds_both_aaravs_for_their_coach(self):
        got = [s["student_id"] for s in self.ok("list_students", "C02", "coach", name="AARAV")["students"]]
        self.assertEqual(got, ["ST003", "ST011"])

    def test_paused_student_is_listed_with_status(self):
        s = self.ok("list_students", "P013", "parent")["students"][0]
        self.assertEqual(s["status"], "paused")


class Progress(ToolTestCase):
    def entries(self, caller, role, sid, **kw):
        return self.ok("get_progress", caller, role, student_id=sid, **kw)["entries"]

    def test_day_first_dates_are_normalised(self):
        by_id = {e["log_id"]: e["date"] for e in self.entries("P002", "parent", "ST002")}
        self.assertEqual(by_id["L006"], "2026-12-17")  # was '17/12/2026'
        by_id = {e["log_id"]: e["date"] for e in self.entries("P011", "parent", "ST011")}
        self.assertEqual(by_id["L042"], "2026-11-09")  # was '09/11/2026' (9 Nov, not 11 Sep)

    def test_dd_mm_entry_is_found_by_range_filter(self):
        got = self.entries("P004", "parent", "ST006", **{"from": "2026-12-01", "to": "2026-12-31"})
        self.assertEqual([e["log_id"] for e in got], ["L023"])  # '07/12/2026' -> 2026-12-07

    def test_lowercase_student_id_in_log_is_attributed_to_the_right_student(self):
        got = self.entries("P003", "parent", "ST003")
        self.assertIn("L010", [e["log_id"] for e in got])
        self.assertTrue(all(e["student_id"] == "ST003" for e in got))

    def test_range_is_inclusive_sorted_and_open_ended_ok(self):
        got = self.entries("P012", "parent", "ST012", **{"from": "2026-12-05", "to": "2026-12-17"})
        self.assertEqual([e["date"] for e in got], ["2026-12-05", "2026-12-10", "2026-12-17"])
        self.assertEqual(len(self.entries("P012", "parent", "ST012", **{"from": "2026-12-10"})), 2)
        self.assertEqual(len(self.entries("P012", "parent", "ST012", to="2026-11-06")), 1)
        self.assertEqual(self.entries("P012", "parent", "ST012", **{"from": "2027-01-01"}), [])

    def test_bad_ranges_rejected(self):
        self.err("invalid_request", "get_progress", "P012", "parent", student_id="ST012",
                 **{"from": "2026-12-20", "to": "2026-12-01"})
        for bad in ("17/12/2026", "2026-13-01", "yesterday", 20261201):
            self.err("invalid_request", "get_progress", "P012", "parent", student_id="ST012", **{"from": bad})

    def test_student_with_no_logs_says_so(self):
        d = self.ok("get_progress", "P015", "parent", student_id="ST015")
        self.assertEqual(d["entries"], [])
        self.assertIn("No progress", d["note"])

    def test_logged_by_is_not_exposed(self):
        self.assertTrue(all("logged_by" not in e for e in self.entries("P012", "parent", "ST012")))


class Roadmaps(ToolTestCase):
    def test_new_student_without_roadmap_gets_not_found_not_an_empty_guess(self):
        msg = self.err("not_found", "get_roadmap", "P015", "parent", student_id="ST015")
        self.assertIn("No roadmap", msg)

    def test_stale_roadmap_conflict_with_newer_log_is_flagged(self):
        # ST002: roadmap (1 Dec) says 'Build the first prototype' is done; log L057 (18 Dec) says pending.
        d = self.ok("get_roadmap", "P002", "parent", student_id="ST002")
        self.assertIn("L057", d["warnings"][0])
        m = d["goals"][0]["milestones"][1]
        self.assertEqual(m["milestone_id"], "ST002-G1-M2")
        self.assertIn("status_conflict", m)

    def test_no_warnings_when_sources_agree(self):
        for sid, pid in (("ST001", "P001"), ("ST003", "P003"), ("ST012", "P012")):
            self.assertNotIn("warnings", self.ok("get_roadmap", pid, "parent", student_id=sid))


class FaqSearch(ToolTestCase):
    def ids(self, q, caller="P001", role="parent"):
        return [r["faq_id"] for r in self.ok("search_faqs", caller, role, query=q)["results"]]

    def test_conflicting_reschedule_policy_returns_only_the_newer_entry(self):
        got = self.ids("how do I reschedule a session")
        self.assertEqual(got[0], "F017")
        self.assertNotIn("F002", got)
        self.assertIn("12 hours", self.ok("search_faqs", "P001", "parent",
                                           query="reschedule")["results"][0]["answer"])

    def test_conflicting_refund_policy_returns_only_the_newer_entry(self):
        got = self.ids("what is the refund policy")
        self.assertEqual(got[0], "F018")
        self.assertNotIn("F003", got)

    def test_typical_questions_hit_the_right_entry_first(self):
        cases = {"how long is a mentor session": "F004", "winter break": "F016",
                 "when are workshops": "F009", "can I change my mentor": "F010",
                 "sibling discount": "F015", "do I get a certificate": "F023",
                 "whatsapp support hours": "F022", "can the programme be paused": "F011",
                 "payment methods": "F014", "rescheduling": "F017"}
        for q, want in cases.items():
            with self.subTest(q=q):
                self.assertEqual(self.ids(q)[0], want)

    def test_unanswerable_query_returns_empty_with_a_note_not_a_guess(self):
        d = self.ok("search_faqs", "P001", "parent", query="what is the capital of france")
        self.assertEqual(d["results"], [])
        self.assertIn("note", d)

    def test_blank_query_is_invalid(self):
        for q in ("", "   ", None, 5):
            self.err("invalid_request", "search_faqs", "P001", "parent", query=q)
