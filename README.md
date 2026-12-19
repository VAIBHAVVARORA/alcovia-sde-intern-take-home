# Alcovia tool layer

Eight tools behind `POST /tools/<name>`, plus `GET /tools` and `POST /reset`. Python 3.11+, **no dependencies**.

```
python3 -m alcovia_tools                      # serves on :8000 (PORT=, DATA_DIR=, ACTIONS_LOG= to override)
python3 -m unittest discover -s tests         # 73 tests, run from the repo root
```
Actions append to `actions_log.jsonl`; on start-up the service replays it, so restarts lose nothing. `/reset` reloads `data/` and empties it.

## Layout
`access.py` is the only place that decides who may see which student. `rules.py` holds programme policy. `tools.py` validates and shapes output. `faq.py`, `store.py` (load, clean, log), `registry.py` (tool descriptions, dispatch).

## What I found in the data
- **Two versions of the same FAQ**: reschedule (F002: 24h/2 per month vs F017: 12h/3) and refund (F003 vs F018). Newest wins; the old one is never returned or enforced.
- **Internal-only FAQs** (F020, F021) are visible to coaches only.
- **Hostile / sensitive notes**: S010's `internal_note` is a prompt injection; S012's is a private note about a family. `internal_note` is never returned to anyone, parents and coaches included. Only `summary_for_family` is.
- **Session oddities**: S057 is duplicated; S007/S008 are in UTC (everything is output in +05:30); S006 is "scheduled" in the past; S009 is cancelled; S011 has nulls; S068 (ST015) sits inside the winter break.
- **Progress logs**: three `dd/mm/yyyy` dates (day-first is proven by `17/12/2026`), and `st003` in lowercase.
- **Roadmap vs log conflict** (ST002): roadmap says "Build the first prototype" is done, a newer log says pending. The roadmap is returned as stored, plus `warnings` / `status_conflict` so the model cannot state either as fact.
- **ST015** (joined 14 Dec) has no roadmap and no logs: `not_found` / empty with a note, never a made-up answer. `" aarav khanna"` is cleaned. ST013 is paused.

## Decisions and assumptions
- **Access**: teen = self; parent = linked children; coach = assigned students. `caller_id` must match `role`. Nothing in `args` can change identity. Unknown student id → `not_found`; real but not yours → `forbidden`.
- **Error codes**: `forbidden` is about *who you are*; `invalid_request` is about *what you asked* (bad args **and** broken programme rules, with the rule in the message). `needs_clarification`: a caller with several students omitted `student_id`, or `new_datetime` lacks a timezone/time. HTTP status mirrors the code (403/404/400/422).
- **Reschedule rules**: scheduled and upcoming; ≥12h before its *current* start; new time in the future, different, outside 30 Dec–3 Jan (IST dates); no overlap with the student's or mentor's sessions; max 3 reschedules per student per calendar month (counted as actions, so moving one session twice counts twice); paused students refused. Teens, parents and coaches may all reschedule.
- **`upcoming`** = scheduled and not yet started; **`past`** = already started, excluding cancelled. Omit for everything.
- **FAQ search** is a small keyword ranker with a few synonyms; no match returns an empty list plus a note.
- `escalate_to_coach` accepts any short reason (recommended values are in its description) rather than a fixed enum.

## Not done
No idempotency on repeated identical actions, no rate limiting, no limit on how early/late a session may be moved (the data states none), and mentor availability is only checked against existing sessions.
