"""Loads the JSON dataset, cleans it once, and owns all mutable state.

Cleaning applied at load time (see README "What I found in the data"):
  * duplicate session rows collapsed (S057 appears twice)
  * session times parsed to aware datetimes (some are UTC, most are +05:30)
  * progress-log student ids upper-cased ('st003') and dd/mm/yyyy dates parsed
  * student names trimmed and de-lowercased (' aarav khanna')
Mutable state (reschedules, tasks, feedback) is persisted only as lines in
actions_log.jsonl and replayed on start-up, so the log is the single source of truth.
"""
import json
import threading
from datetime import datetime
from pathlib import Path

from .timeutil import parse_aware, parse_record_date, to_ist_iso, IST


def _clean_name(name: str) -> str:
    name = " ".join(name.split())
    return name.title() if name == name.lower() else name


def _read(data_dir: Path, name: str):
    with open(data_dir / name, encoding="utf-8") as f:
        return json.load(f)


class Store:
    def __init__(self, data_dir: Path, log_path: Path):
        self.data_dir = Path(data_dir)
        self.log_path = Path(log_path)
        self.lock = threading.RLock()
        self.load(replay=True)

    # ------------------------------------------------------------------ loading
    def load(self, replay: bool):
        d = self.data_dir
        self.now = parse_aware(_read(d, "meta.json")["now"])

        self.students = {}
        for s in _read(d, "students.json"):
            s = dict(s, name=_clean_name(s["name"]))
            self.students[s["student_id"]] = s
        self.parents = {p["parent_id"]: p for p in _read(d, "parents.json")}
        self.coaches = {c["coach_id"]: c for c in _read(d, "coaches.json")}
        self.roadmaps = {r["student_id"]: r for r in _read(d, "roadmaps.json")}
        self.faqs = _read(d, "faqs.json")

        self.sessions = {}
        for s in _read(d, "sessions.json"):
            if s["session_id"] in self.sessions:  # exact duplicate row (S057)
                continue
            s = dict(s)
            s["start_dt"] = parse_aware(s["start"])
            self.sessions[s["session_id"]] = s

        self.progress = []
        for p in _read(d, "progress_logs.json"):
            self.progress.append({
                "log_id": p["log_id"],
                "student_id": p["student_id"].strip().upper(),
                "date": parse_record_date(p["date"]),
                "text": p["text"],
            })

        self.reschedules, self.tasks, self.feedback = [], [], []
        if replay:
            self._replay()
        else:
            self.log_path.write_text("")
        self.log_path.touch()  # the log file always exists, even before the first action

    def reset(self):
        with self.lock:
            self.load(replay=False)

    # ------------------------------------------------------------------ action log
    def _replay(self):
        if not self.log_path.exists():
            return
        for line in self.log_path.read_text().splitlines():
            if line.strip():
                self._apply(json.loads(line))

    def _apply(self, entry: dict):
        kind, res = entry["action"], entry["result"]
        if kind == "reschedule_session":
            s = self.sessions[res["session_id"]]
            s["start_dt"] = parse_aware(res["new_start"])
            s["start"] = res["new_start"]
            self.reschedules.append({"student_id": res["student_id"], "session_id": res["session_id"],
                                     "ts": parse_aware(entry["ts"])})
        elif kind == "escalate_to_coach":
            self.tasks.append(res)
        elif kind == "log_feedback":
            self.feedback.append(res)

    def record(self, action: str, caller_id: str, role: str, args: dict, result: dict):
        """Apply a successful action to memory and append it to the log (caller holds lock)."""
        entry = {"ts": to_ist_iso(self.now), "action": action, "caller_id": caller_id,
                 "role": role, "args": args, "result": result}
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
        self._apply(entry)

    # ------------------------------------------------------------------ helpers
    def month_key(self, dt: datetime):
        d = dt.astimezone(IST)
        return (d.year, d.month)
