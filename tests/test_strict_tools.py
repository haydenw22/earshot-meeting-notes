"""Claude tool calls go out with strict tool use (own-Claude-key path).

On 14 Dec 2026 a 45-minute meeting's notes failed with "3 validation errors for
MeetingNotes": Claude sent attendees as prose ("Jesiah, Ethan, Hayden (...)")
and action_items / sections as text wrapped in leaked '<parameter name=...>'
markup. Run live four times on that transcript, the notes call came back broken
four times out of four without strict mode and valid every time with it.
v0.39.1 only rescued lists sent as clean JSON text, so it let these through.

These checks drive the real anthropic SDK (only the HTTP transport is faked,
so the request body is really encoded) and the create_with_tool fallbacks.

Run:  python tests/test_strict_tools.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import anthropic  # noqa: E402
import httpx  # noqa: E402

from meeting_notes.notes import anthropic_client  # noqa: E402
from meeting_notes.qa import ask  # noqa: E402

failures = 0


def check(label, cond):
    global failures
    print(("  ok  " if cond else " FAIL ") + label)
    if not cond:
        failures += 1


def objects(schema, path="$"):
    """Every (path, object schema) in a JSON Schema."""
    if isinstance(schema, dict):
        kind = schema.get("type")
        if kind == "object" or (isinstance(kind, list) and "object" in kind):
            yield path, schema
        for key, value in schema.items():
            yield from objects(value, f"{path}.{key}")
    elif isinstance(schema, list):
        for i, value in enumerate(schema):
            yield from objects(value, f"{path}[{i}]")


NOTES = {"title": "Budget sync", "summary": "Agreed the budget.", "attendees": ["Sam"],
         "action_items": [{"task": "Send the budget", "owner": "Sam", "done": False, "due": None}],
         "sections": [{"heading": "Budget", "bullets": ["Capped at **$4,000**."]}]}


class FakeApi:
    """An httpx transport standing in for api.anthropic.com. `refuse` maps a
    word found in the request to the 400 message the API answers with."""

    def __init__(self, tool_input, refuse=None):
        self.bodies = []
        self.tool_input = tool_input
        self.refuse = refuse or {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.bodies.append(body)
        for when, message in self.refuse.items():
            if when(body):
                return httpx.Response(400, json={"type": "error", "error": {
                    "type": "invalid_request_error", "message": message}})
        tool = body["tools"][0]["name"]
        return httpx.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": body["model"],
            "content": [{"type": "tool_use", "id": "toolu_1", "name": tool, "input": self.tool_input}],
            "stop_reason": "tool_use", "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 5},
        })


def run_notes(api: FakeApi, model="claude-sonnet-5"):
    real = anthropic.Anthropic

    def client(**kw):
        return real(**kw, max_retries=0, http_client=httpx.Client(transport=httpx.MockTransport(api)))

    anthropic.Anthropic = client
    try:
        return anthropic_client.generate_notes("[00:01] Me: We agreed the budget.", api_key="k", model=model)
    finally:
        anthropic.Anthropic = real


print("== notes: the request the SDK really sends is strict ==")
api = FakeApi(NOTES)
notes = run_notes(api)
sent = api.bodies[0]["tools"][0]
check("notes come back", notes.title == "Budget sync" and notes.attendees == ["Sam"])
check("one request", len(api.bodies) == 1)
check("record_meeting_notes goes out with strict: true", sent["name"] == "record_meeting_notes" and sent.get("strict") is True)
open_ones = [p for p, o in objects(sent["input_schema"]) if o.get("additionalProperties") is not False]
check(f"every object in the sent schema is closed: open {open_ones}", not open_ones and len(list(objects(sent["input_schema"]))) == 3)
check("attendees is required, so strict mode cannot drop it", "attendees" in sent["input_schema"]["required"])
check("still a forced call", api.bodies[0]["tool_choice"] == {"type": "tool", "name": "record_meeting_notes"})
check("the module's TOOL is not changed in place", "strict" not in anthropic_client.TOOL
      and "additionalProperties" not in anthropic_client.TOOL["input_schema"])

print("== notes: a model that refuses forced tool calls retries with auto, still strict ==")
FORCED = 'tool_choice: type "tool" and "any" are not supported for this model.'
api = FakeApi(NOTES, refuse={lambda b: b["tool_choice"]["type"] == "tool": FORCED})
notes = run_notes(api, model="claude-sonnet-5-5")
check("notes come back", notes.title == "Budget sync")
check("two requests: forced, then auto", [b["tool_choice"]["type"] for b in api.bodies] == ["tool", "auto"])
check("the auto retry is strict too", api.bodies[1]["tools"][0].get("strict") is True)

print("== notes: if a model ever refuses strict mode, the call goes again without it ==")
api = FakeApi(NOTES, refuse={lambda b: b["tools"][0].get("strict"): "tools.0.strict: Extra inputs are not permitted"})
notes = run_notes(api)
check("notes come back", notes.title == "Budget sync")
check("second request drops strict and the closed schema",
      len(api.bodies) == 2 and "strict" not in api.bodies[1]["tools"][0]
      and "additionalProperties" not in api.bodies[1]["tools"][0]["input_schema"])

print("== notes: any other 400 is reported, not retried ==")
api = FakeApi(NOTES, refuse={lambda b: True: "prompt is too long: 250000 tokens > 200000 maximum"})
try:
    run_notes(api)
    check("raises", False)
except RuntimeError as e:
    check("raises the API error", "prompt is too long" in str(e))
check("only one request", len(api.bodies) == 1)

print("== Ask: both tools go out strict ==")
for tool in (ask.SELECT_TOOL, ask.ANSWER_TOOL):
    api = FakeApi({"meeting_ids": [1]} if tool is ask.SELECT_TOOL else {"answer": "x", "citations": []})
    client = anthropic.Anthropic(api_key="k", max_retries=0,
                                 http_client=httpx.Client(transport=httpx.MockTransport(api)))
    anthropic_client.create_with_tool(client, tool=tool, system="s", max_tokens=100, model="claude-haiku-4-5",
                                      messages=[{"role": "user", "content": "q"}])
    sent = api.bodies[0]["tools"][0]
    open_ones = [p for p, o in objects(sent["input_schema"]) if o.get("additionalProperties") is not False]
    check(f"{tool['name']} is strict with every object closed", sent.get("strict") is True and not open_ones)

print(f"\n{'all checks passed' if not failures else f'{failures} check(s) FAILED'}")
sys.exit(1 if failures else 0)
