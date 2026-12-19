"""End-to-end over real HTTP: envelope, status codes, GET /tools, POST /reset."""
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from alcovia_tools.server import make_handler
from alcovia_tools.store import Store
from helpers import DATA


class Http(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = Path(self.tmp.name) / "actions_log.jsonl"
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(Store(DATA, self.log)))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_port}"
        self.addCleanup(lambda: (self.srv.shutdown(), self.srv.server_close(), self.tmp.cleanup()))

    def req(self, method, path, body=None, raw=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        r = urllib.request.Request(self.base + path, data=data, method=method)
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def tool(self, name, caller, role, **args):
        return self.req("POST", f"/tools/{name}", {"caller_id": caller, "role": role, "args": args})

    def test_get_tools_describes_all_eight_for_a_model(self):
        status, tools = self.req("GET", "/tools")
        self.assertEqual(status, 200)
        self.assertEqual([t["name"] for t in tools], ["list_students", "get_roadmap", "list_sessions", "get_progress",
                                                     "search_faqs", "reschedule_session", "escalate_to_coach", "log_feedback"])
        for t in tools:
            self.assertGreater(len(t["description"]), 120, t["name"])
            self.assertEqual(t["input_schema"]["type"], "object")
            self.assertTrue(set(t["input_schema"]["required"]) <= set(t["input_schema"]["properties"]))
            self.assertNotIn("handler", t)
        by = {t["name"]: t for t in tools}
        self.assertEqual(by["reschedule_session"]["input_schema"]["required"], ["session_id", "new_datetime"])
        self.assertIn("ACTION", by["reschedule_session"]["description"])
        self.assertIn("needs_clarification", by["get_roadmap"]["description"])

    def test_success_and_error_envelopes_and_statuses(self):
        status, body = self.tool("list_students", "P001", "parent")
        self.assertEqual((status, body["ok"]), (200, True))
        for (name, caller, role, args), (want_status, want_code) in {
            ("get_roadmap", "P001", "parent", ("ST002",)): (403, "forbidden"),
            ("get_roadmap", "P001", "parent", ("ST099",)): (404, "not_found"),
            ("get_roadmap", "P001", "parent", ("nope",)): (400, "invalid_request"),
            ("get_roadmap", "P004", "parent", (None,)): (422, "needs_clarification"),
        }.items():
            args = {"student_id": args[0]} if args[0] else {}
            status, body = self.tool(name, caller, role, **args)
            self.assertEqual((status, body["ok"], body["error"]["code"]), (want_status, False, want_code))
            self.assertIsInstance(body["error"]["message"], str)

    def test_bad_requests_never_crash_the_server(self):
        self.assertEqual(self.req("POST", "/tools/list_students", raw=b"{not json")[0], 400)
        self.assertEqual(self.req("POST", "/tools/list_students", raw=b"[]")[1]["error"]["code"], "invalid_request")
        self.assertEqual(self.req("POST", "/tools/nope", {"caller_id": "P001", "role": "parent"})[0], 404)
        self.assertEqual(self.req("GET", "/elsewhere")[0], 404)
        self.assertEqual(self.tool("list_students", "P001", "parent")[0], 200)  # still alive

    def test_reset_restores_data_and_clears_log(self):
        self.tool("reschedule_session", "P001", "parent", session_id="S001", new_datetime="2027-01-06T17:30:00+05:30")
        self.tool("log_feedback", "P001", "parent", student_id="ST001", text="hello")
        self.assertEqual(len(self.log.read_text().splitlines()), 2)
        self.assertEqual(self.req("POST", "/reset", {})[1], {"ok": True, "data": {"reset": True}})
        self.assertEqual(self.log.read_text(), "")
        _, body = self.tool("list_sessions", "P001", "parent", student_id="ST001", status="upcoming")
        self.assertEqual(body["data"]["sessions"][0]["start"], "2026-12-22T18:00:00+05:30")
        _, body = self.tool("log_feedback", "P001", "parent", student_id="ST001", text="again")
        self.assertEqual(body["data"]["feedback"]["feedback_id"], "FB-0001")  # counters restart too


if __name__ == "__main__":
    unittest.main()
