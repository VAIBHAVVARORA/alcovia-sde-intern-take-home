import tempfile
import unittest
from pathlib import Path

from alcovia_tools.registry import dispatch
from alcovia_tools.store import Store

DATA = Path(__file__).resolve().parent.parent / "data"


class ToolTestCase(unittest.TestCase):
    """Fresh store + temp action log per test, so tests never depend on each other."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.log_path = Path(self._tmp.name) / "actions_log.jsonl"
        self.store = Store(DATA, self.log_path)
        self.addCleanup(self._tmp.cleanup)

    def call(self, tool, caller, role, /, **args):
        return dispatch(self.store, tool, {"caller_id": caller, "role": role, "args": args})

    def ok(self, tool, caller, role, /, **kw):
        r = self.call(tool, caller, role, **kw)
        self.assertTrue(r["ok"], r)
        return r["data"]

    def err(self, code, tool, caller, role, /, **kw):
        r = self.call(tool, caller, role, **kw)
        self.assertFalse(r["ok"], f"expected {code}, got success: {r}")
        self.assertEqual(r["error"]["code"], code, r)
        return r["error"]["message"]

    def log_lines(self):
        text = self.log_path.read_text()
        return [l for l in text.splitlines() if l.strip()]
