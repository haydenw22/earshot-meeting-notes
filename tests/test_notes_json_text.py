"""Notes whose lists arrive as JSON text instead of lists.

On 9 Dec 2026 a 56-minute meeting's notes failed with "Earshot Plus returned
notes we couldn't read: 1 validation error for MeetingNotes sections Input
should be a valid list ... input_value='[{"heading": "Staffing /...', input_type=str".
Claude had filled the notes tool call with `sections` as a JSON-encoded string.
These checks drive that exact shape through the Plus path (a real httpx.Response,
so httpx's own JSON decoding runs) and the own-Claude-key path, and check that
real strings and non-JSON text are still left alone.

Run:  QT_QPA_PLATFORM=offscreen python tests/test_notes_json_text.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="earshot_test_")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from meeting_notes.config import Config  # noqa: E402
from meeting_notes.notes import anthropic_client, earshot_llm  # noqa: E402
from meeting_notes.notes import service as nservice  # noqa: E402
from meeting_notes.notes.schema import MeetingNotes  # noqa: E402


def check(label, cond):
    print(("  ok  " if cond else " FAIL ") + label)
    assert cond, label


SECTIONS = [
    {
        "heading": "Staffing / onboarding",
        "bullets": ["New starter begins **Monday**.", "Agreed on the wiki path structure."],
    },
    {"heading": "Budget", "bullets": ["Capped at **$4,000** for Q1."]},
]
ACTIONS = [{"task": "Send the wiki outline", "owner": "Hayden", "done": False, "due": "2026-12-12"}]


def main() -> int:
    ccfg = Config()
    ccfg.account_mode = "cloud"
    ccfg.cloud_token = "tok"

    print("== Earshot Plus: sections sent as JSON text (the 9 Dec reply) ==")
    body = json.dumps({
        "title": "Staffing and budget for the wiki project",
        "summary": "Covered onboarding and the Q1 budget.",
        "attendees": ["Hayden"],
        "action_items": ACTIONS,
        "sections": json.dumps(SECTIONS),
    }).encode()
    orig_post = earshot_llm.httpx.post
    earshot_llm.httpx.post = lambda url, headers=None, json=None, timeout=None: httpx.Response(
        200, content=b"   " + body)
    try:
        notes = nservice.generate_notes("hello team", ccfg, human_date="9 Dec 2026")
    finally:
        earshot_llm.httpx.post = orig_post
    check("notes are read instead of failing", isinstance(notes, MeetingNotes))
    check("both sections kept, in order",
          [s.heading for s in notes.sections] == ["Staffing / onboarding", "Budget"])
    check("bullets kept", notes.sections[0].bullets[1] == "Agreed on the wiki path structure.")
    check("action items still arrive as suggestions",
          notes.action_items[0].task == "Send the wiki outline" and notes.action_items[0].confirmed is False)

    print("== own Claude key: the same reply from the tool call ==")
    tool_input = {
        "title": "t", "summary": "s", "attendees": json.dumps(["Hayden"]),
        "action_items": json.dumps(ACTIONS), "sections": json.dumps(SECTIONS),
    }
    orig_create = anthropic_client.create_with_tool
    anthropic_client.create_with_tool = lambda client, **kw: SimpleNamespace(content=[
        SimpleNamespace(type="tool_use", name="record_meeting_notes", input=tool_input)])
    try:
        notes = anthropic_client.generate_notes("hello team", api_key="sk-test")
    finally:
        anthropic_client.create_with_tool = orig_create
    check("own-key notes read with every list as JSON text",
          notes.attendees == ["Hayden"] and len(notes.action_items) == 1 and len(notes.sections) == 2)

    print("== nested text: one section, or its bullets, as JSON text ==")
    notes = MeetingNotes.model_validate({
        "title": "t", "summary": "s",
        "sections": [json.dumps(SECTIONS[1]), {"heading": "Staffing", "bullets": json.dumps(["a", "b"])}],
        "action_items": [json.dumps(ACTIONS[0])],
    })
    check("a section sent as JSON text decoded", notes.sections[0].heading == "Budget")
    check("bullets sent as JSON text decoded", notes.sections[1].bullets == ["a", "b"])
    check("an action item sent as JSON text decoded", notes.action_items[0].due == "2026-12-12")

    print("== real strings are never touched ==")
    notes = MeetingNotes.model_validate({
        "title": '["Draft"] wiki plan', "summary": "[1, 2]",
        "sections": [{"heading": "[]", "bullets": ['{"a": 1}', "[x]"]}],
    })
    check("title starting with [ stays as written", notes.title == '["Draft"] wiki plan')
    check("summary holding valid JSON stays as written", notes.summary == "[1, 2]")
    check("heading of [] stays as written", notes.sections[0].heading == "[]")
    check("bullets holding JSON stay as written", notes.sections[0].bullets == ['{"a": 1}', "[x]"])

    print("== text that isn't a JSON list is still refused ==")
    for label, sections in (("plain text", "Staffing, budget"), ("a JSON object", '{"heading": "x"}')):
        try:
            MeetingNotes.model_validate({"title": "t", "summary": "s", "sections": sections})
            check(f"{label} in sections refused", False)
        except ValidationError:
            check(f"{label} in sections refused", True)

    print("\nNOTES JSON TEXT TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
