"""Tests for the v0.10–v0.14 feature batch: local-LLM notes parsing, share-HTML
export, Todoist send/dedupe, call-detection helpers, and the notes-provider
dispatcher. All network calls are stubbed.

Run:  python tests/test_features2.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="earshot_test_")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from meeting_notes.config import Config  # noqa: E402
from meeting_notes.integrations import todoist  # noqa: E402
from meeting_notes.notes import openai_llm, share  # noqa: E402
from meeting_notes.notes import service as notes_service  # noqa: E402
from meeting_notes.storage.repository import Meeting  # noqa: E402
from meeting_notes.util import mic_usage  # noqa: E402


def check(label, cond):
    print(("  ok  " if cond else " FAIL ") + label)
    assert cond, label


NOTES_JSON = {
    "title": "Budget sync",
    "summary": "We agreed the Q3 budget.",
    "attendees": ["Hayden", "Sam"],
    "action_items": [
        {"task": "Send the budget sheet", "owner": "Sam", "done": False},
        {"task": "Book venue", "owner": None, "done": True},
        {"task": "Chase invoices", "owner": "Hayden", "done": False, "todoist_id": "T-1"},
    ],
    "sections": [{"heading": "Decisions", "bullets": ["Budget is **$50k**"]}],
}


def main() -> int:
    print("== openai_llm: JSON extraction ==")
    ex = openai_llm._extract_json
    check("plain object", ex('{"a": 1}') == {"a": 1})
    check("fenced json", ex('```json\n{"a": 1}\n```') == {"a": 1})
    check("prose around object", ex('Sure! Here it is: {"a": 1} hope that helps') == {"a": 1})
    try:
        ex("no json here")
        check("garbage raises", False)
    except ValueError:
        check("garbage raises", True)

    print("== openai_llm: notes via stubbed chat ==")
    calls = {}

    def fake_chat(base_url, api_key, model, system, user, *, want_json, max_tokens):
        calls["system"] = system
        calls["user"] = user
        return "```json\n" + json.dumps(NOTES_JSON) + "\n```"

    orig = openai_llm._chat
    openai_llm._chat = fake_chat
    try:
        notes = openai_llm.generate_notes(
            "[00:01] Me: hello", base_url="http://localhost:11434/v1", model="llama3.1",
            attendees=["Hayden"], human_date="2 Jul 2026", extra_instructions="Use British English.",
        )
        check("valid MeetingNotes returned", notes.title == "Budget sync")
        check("schema embedded in system prompt", "record_meeting_notes" in calls["system"]
              or "action_items" in calls["system"])
        check("custom instructions included", "British English" in calls["system"])
        check("transcript fenced as data", "<transcript>" in calls["user"])
    finally:
        openai_llm._chat = orig

    print("== openai_llm: OpenAI's current models reject max_tokens and temperature ==")
    # Every other test stubs _chat, so the real request body was never checked.
    # The GPT-5 family and the o-series answer 400 to `max_tokens` (they want
    # `max_completion_tokens`) and to any temperature but the default. The only
    # retry used to drop response_format, so notes failed on those models.
    import httpx

    def _err(req, message, param, code):
        return httpx.Response(400, request=req, json={"error": {
            "message": message, "type": "invalid_request_error", "param": param, "code": code}})

    sent = []

    def gpt5_post(url, json=None, headers=None, timeout=None):
        req = httpx.Request("POST", url, json=json, headers=headers)
        sent.append(dict(json))
        if "max_tokens" in json:
            return _err(req, "Unsupported parameter: 'max_tokens' is not supported with this model. "
                             "Use 'max_completion_tokens' instead.", "max_tokens", "unsupported_parameter")
        if "temperature" in json:
            return _err(req, "Unsupported value: 'temperature' does not support 0.2 with this model. "
                             "Only the default (1) value is supported.", "temperature", "unsupported_value")
        return httpx.Response(200, request=req,
                              json={"choices": [{"message": {"content": '{"ok": true}'}}]})

    def ollama_post(url, json=None, headers=None, timeout=None):
        req = httpx.Request("POST", url, json=json, headers=headers)
        sent.append(dict(json))
        if "response_format" in json:  # an older local server without JSON mode
            return httpx.Response(400, request=req, json={"error": "response_format is not supported"})
        return httpx.Response(200, request=req,
                              json={"choices": [{"message": {"content": '{"ok": true}'}}]})

    orig_post = httpx.post
    try:
        httpx.post = gpt5_post
        out = openai_llm._chat("https://api.openai.com/v1", "sk-x", "gpt-5-mini", "sys", "user",
                               want_json=True, max_tokens=4000)
        final = sent[-1]
        check("the request succeeds after adapting", out == '{"ok": true}')
        check("max_tokens became max_completion_tokens",
              "max_tokens" not in final and final.get("max_completion_tokens", 0) >= 4000)
        check("the rejected temperature is dropped", "temperature" not in final)
        check("JSON mode is kept (it was never the problem)",
              final.get("response_format") == {"type": "json_object"})

        sent.clear()
        httpx.post = ollama_post
        out = openai_llm._chat("http://localhost:11434/v1", "", "llama3.1", "sys", "user",
                               want_json=True, max_tokens=4000)
        final = sent[-1]
        check("a server without JSON mode still gets its retry", out == '{"ok": true}' and len(sent) == 2)
        check("local servers keep max_tokens and temperature",
              final.get("max_tokens") == 4000 and final.get("temperature") == 0.2
              and "response_format" not in final)
    finally:
        httpx.post = orig_post

    print("== notes provider dispatcher ==")
    cfg = Config()
    cfg.notes_provider = "anthropic"
    cfg.anthropic_api_key = ""
    os.environ.pop("ANTHROPIC_API_KEY", None)
    check("anthropic not ready without key", not notes_service.ready(cfg))
    # "openai" (S3: hosted OpenAI-compatible cloud) needs base url + model + key.
    cfg.notes_provider = "openai"
    cfg.llm_base_url = "https://api.openai.com/v1"
    cfg.llm_model = ""
    cfg.llm_api_key = ""
    check("openai not ready without model", not notes_service.ready(cfg))
    cfg.llm_model = "gpt-4o-mini"
    check("openai not ready without key", not notes_service.ready(cfg))
    cfg.llm_api_key = "sk-x"
    check("openai ready with url+model+key", notes_service.ready(cfg))
    check("hint mentions settings", "Settings" in notes_service.missing_hint(cfg))
    # "local" (S3: fully local server) needs base url + model but NOT a key.
    cfg.notes_provider = "local"
    cfg.local_llm_base_url = "http://localhost:11434/v1"
    cfg.local_llm_model = ""
    check("local not ready without model", not notes_service.ready(cfg))
    cfg.local_llm_model = "llama3.1"
    check("local ready with url+model (no key needed)", notes_service.ready(cfg))
    check("local hint mentions settings", "Settings" in notes_service.missing_hint(cfg))

    print("== share HTML export ==")
    m = Meeting(id=7, title="Budget sync", date_text="2 Jul 2026", attendees=["Hayden", "Sam"],
                duration_secs=1860, transcript="[00:01] Me: hello <script>alert(1)</script>",
                notes_json=json.dumps(NOTES_JSON))
    doc = share.to_share_html(m, include_transcript=True)
    check("standalone document", doc.startswith("<!doctype html") and "</html>" in doc)
    check("title + summary present", "Budget sync" in doc and "Q3 budget" in doc)
    check("bold markdown rendered", "<b>$50k</b>" in doc)
    check("transcript included when asked", "Full transcript" in doc)
    check("script tags escaped", "<script>" not in doc and "&lt;script&gt;" in doc)
    doc2 = share.to_share_html(m, include_transcript=False)
    check("transcript omitted when not asked", "Full transcript" not in doc2)

    print("== todoist: send + dedupe ==")
    created = []

    def fake_create(token, content, description="", due_date=None, timeout=15.0):
        created.append(content)
        return f"T-{len(created)}"

    orig_create = todoist.create_task
    todoist.create_task = fake_create
    try:
        notes = json.loads(json.dumps(NOTES_JSON))
        sent, skipped = todoist.send_open_items("tok", notes, meeting_title="Budget sync",
                                                date_text="2 Jul 2026")
        check("sends only open, unsent items", sent == 1 and created == ["Send the budget sheet"])
        check("skips already-sent items", skipped == 1)
        check("done items never sent", "Book venue" not in created)
        check("todoist_id stored on the item", notes["action_items"][0]["todoist_id"] == "T-1")
        sent2, skipped2 = todoist.send_open_items("tok", notes, meeting_title="x", date_text="y")
        check("second send is a no-op", sent2 == 0 and skipped2 == 2)
    finally:
        todoist.create_task = orig_create
    try:
        todoist.send_open_items("", {}, meeting_title="x", date_text="y")
        check("blank token raises", False)
    except todoist.TodoistError:
        check("blank token raises", True)

    print("== todoist: the real request goes to the live API ==")
    # Every other Todoist test stubs create_task, which is how a dead endpoint
    # went unnoticed: Todoist shut down /rest/v2 (it answers 410 Gone) in favour
    # of /api/v1. Drive the real httpx encoder and check where the request goes.
    import httpx
    seen = []

    def fake_post(url, **kw):
        req = httpx.Request("POST", url, headers=kw.get("headers"), json=kw.get("json"))
        seen.append(req)
        return httpx.Response(200, json={"id": "6XGgmFVcrG5RRjVr"}, request=req)

    def fake_get(url, **kw):
        req = httpx.Request("GET", url, headers=kw.get("headers"))
        seen.append(req)
        return httpx.Response(200, json={"results": [], "next_cursor": None}, request=req)

    orig_post, orig_get = httpx.post, httpx.get
    httpx.post, httpx.get = fake_post, fake_get
    try:
        tid = todoist.create_task("tok", "Send the budget sheet", "From meeting: Budget sync",
                                  due_date="2026-07-30")
        req = seen[-1]
        check("create_task posts to the unified API v1",
              str(req.url) == "https://api.todoist.com/api/v1/tasks")
        check("task body carries content, description and due_date",
              json.loads(req.read()) == {"content": "Send the budget sheet",
                                         "description": "From meeting: Budget sync",
                                         "due_date": "2026-07-30"})
        check("bearer token sent", req.headers["authorization"] == "Bearer tok")
        check("task id returned", tid == "6XGgmFVcrG5RRjVr")
        check("ping authenticates against v1 projects",
              todoist.ping("tok") and str(seen[-1].url) == "https://api.todoist.com/api/v1/projects")
        check("nothing touches the retired REST v2", all("/rest/v2" not in str(r.url) for r in seen))
    finally:
        httpx.post, httpx.get = orig_post, orig_get

    print("== call detection helpers ==")
    fn = mic_usage.friendly_name
    check("zoom exe → Zoom", fn(r"C:#Users#pc#AppData#Zoom#bin#Zoom.exe") == "Zoom")
    check("teams exe → Teams", fn(r"C:#Program Files#ms-teams.exe") == "Microsoft Teams")
    check("chrome exe → browser call", "browser" in fn(r"C:#x#chrome.exe"))
    check("unknown exe → capitalised name", fn(r"C:#y#superapp.exe") == "Superapp")
    check("live query returns a list", isinstance(mic_usage.apps_using_microphone(), list))
    cl = mic_usage.classify
    check("zoom/teams/webex/slack are meeting apps",
          all(cl(e) == "meeting" for e in ("zoom.exe", "CptHost.exe", "ms-teams.exe",
                                           "webexmta.exe", "slack.exe")))
    check("browsers classified as browser",
          all(cl(e) == "browser" for e in ("chrome.exe", "msedge.exe", "firefox.exe")))
    check("games/dictation/anything else never qualify",
          all(cl(e) == "other" for e in ("headliners-win64-shipping.exe", "discord.exe",
                                         "cortana.exe", "obs64.exe")))

    print("\nFEATURE BATCH 2 TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
