"""Tests for the Calendar, Slack and Notion integrations (v0.39.0).

HTTP goes through httpx.MockTransport, so every request is really encoded
(URL, headers, JSON body) and read back by the fake server; nothing reaches
the network and httpx.post is never stubbed.

  - Slack: webhook URL checks, the Block Kit message (limits, mrkdwn,
    escaping), friendly errors, 429 retry, auto-post once from the pipeline
  - Notion: database links, rich text limits, page bodies, create / update in
    place / recreate, batching past 100 blocks, the transcript toggle, errors,
    auto-add once and never overwrite
  - Calendar: iCal parsing (folding, escaping, quoted params), recurrence
    (weekday dailies, intervals, ordinals, BYSETPOS, COUNT, UNTIL, EXDATE,
    moved and cancelled occurrences), time zones across DST with and without
    a system tz database, attendees, choosing the meeting that's on now
  - UI: the Record page fills in the event and keeps its title, the meeting
    page's Send to menu, and the Integrations page's new cards

Run:  QT_QPA_PLATFORM=cocoa python tests/test_integrations.py      (macOS)
      QT_QPA_PLATFORM=offscreen python tests/test_integrations.py
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import tempfile
import time
import types
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="earshot_test_")
os.environ.pop("ANTHROPIC_API_KEY", None)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402

from meeting_notes.config import Config  # noqa: E402
from meeting_notes.integrations import calendar_feed as cf  # noqa: E402
from meeting_notes.integrations import notion, slack  # noqa: E402
from meeting_notes.pipeline import processing  # noqa: E402
from meeting_notes.storage import db as dbmod  # noqa: E402
from meeting_notes.storage.repository import MeetingRepository  # noqa: E402

UTC = dt.timezone.utc
HOOK = "https://hooks.slack.com/services/T000/B000/abcdefghijklmnop"
DB_ID = "0123456789abcdef0123456789abcdef"
DB_UUID = "01234567-89ab-cdef-0123-456789abcdef"
DS_ID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


def check(label, cond):
    print(("  ok  " if cond else " FAIL ") + label)
    assert cond, label


def new_repo() -> MeetingRepository:
    return MeetingRepository(dbmod.connect(Path(tempfile.mkdtemp()) / "i.db"))


NOTES = {
    "title": "Pricing review",
    "summary": "Agreed **$49** pricing & a <beta> launch.",
    "attendees": ["Ana", "Ben"],
    "action_items": [
        {"task": "Send the deck", "owner": "Ana", "done": False, "confirmed": True,
         "due": "2026-12-20"},
        {"task": "Book the room", "done": True, "confirmed": True},
        {"task": "Maybe email legal", "done": False, "confirmed": False},
    ],
    "sections": [{"heading": "Pricing", "bullets": ["Moving to **$49**", "Annual plan later"]}],
}


def make_meeting(repo, **extra):
    m = repo.create(date_text="8th December 2026", date_iso="2026-12-08", attendees=["Ana", "Ben"],
                    agenda="Pricing\nLaunch date")
    repo.update(m.id, title="Pricing review", notes_json=json.dumps(NOTES), status="Done",
                duration_secs=1830, transcript="[00:01] Me: hello\n[00:05] Them: hi", **extra)
    return repo.get(m.id)


# ====================================================================== Slack ==

class SlackHook:
    """A fake webhook endpoint: answers from a queue of (status, body, headers)."""

    def __init__(self, answers=None):
        self.answers = list(answers or [])
        self.requests = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        status, body, headers = self.answers.pop(0) if self.answers else (200, "ok", {})
        return httpx.Response(status, text=body, headers=headers)

    def payloads(self):
        return [json.loads(r.content) for r in self.requests]


def test_slack() -> None:
    print("== Slack: only real Slack webhook links are accepted ==")
    check("a services link is fine", slack.check_url(HOOK) == HOOK)
    check("GovSlack's host is fine",
          slack.check_url("https://hooks.slack-gov.com/services/T/B/x"))
    for bad in ("", "http://hooks.slack.com/services/T/B/x", "https://example.com/services/T/B/x",
                "https://hooks.slack.com.evil.example/services/T/B/x", "https://hooks.slack.com/",
                "hooks.slack.com/services/T/B/x"):
        try:
            slack.check_url(bad)
            ok = False
        except slack.SlackError:
            ok = True
        check(f"refused: {bad or '(blank)'}", ok)

    print("== Slack: the message ==")
    msg = slack.build_message(title="Pricing review", notes=NOTES, date_text="8th December 2026",
                              attendees=["Ana", "Ben"], duration_secs=1830, project="Acme",
                              share_url="https://tryearshot.app/s/abc")
    blocks = msg["blocks"]
    text = json.dumps(msg)
    check("starts with a header holding the title",
          blocks[0]["type"] == "header" and blocks[0]["text"]["text"] == "Pricing review")
    ctx = blocks[1]["elements"][0]["text"]
    check("context line: date, length, people, project",
          all(x in ctx for x in ("8th December 2026", "31 min", "Ana, Ben", "Project: Acme")))
    body = "\n".join(b["text"]["text"] for b in blocks if b["type"] == "section")
    check("**bold** becomes Slack's *bold*", "*$49*" in body and "**" not in body)
    check("&, < and > are escaped", "&amp;" in body and "&lt;beta&gt;" in body and "<beta>" not in body)
    check("open item with owner and due date",
          "☐ Send the deck · *Ana* · due" in body)
    check("done item is ticked", "☑ Book the room" in body)
    check("an AI suggestion says so", "Maybe email legal _(suggested)_" in body)
    check("topics with bullets", "*Pricing*\n• Moving to *$49*" in body)
    check("share link in the footer", "<https://tryearshot.app/s/abc|Open the full notes>" in text)
    check("plain-text fallback for notifications", msg["text"].startswith("Pricing review: Agreed $49"))

    long_title = "x" * 400
    huge = {"summary": "s", "sections": [{"heading": f"H{i}", "bullets": ["word " * 120] * 8}
                                         for i in range(80)]}
    big = slack.build_message(title=long_title, notes=huge)
    check("header kept to Slack's 150 characters", len(big["blocks"][0]["text"]["text"]) <= 150)
    check("never more than 50 blocks", len(big["blocks"]) <= 50)
    check("every section within 3000 characters",
          all(len(b["text"]["text"]) <= 3000 for b in big["blocks"] if b["type"] == "section"))
    check("trimmed notes say so", slack.TRIMMED_NOTE in json.dumps(big["blocks"][-1]))
    one_line = slack.build_message(title="t", notes={"summary": "y" * 7000})
    check("one enormous line is split, not dropped",
          sum(len(b["text"]["text"]) for b in one_line["blocks"] if b["type"] == "section") == 7000)
    empty = slack.build_message(title="", notes=None)
    check("no notes still makes a valid message",
          empty["blocks"][0]["text"]["text"] == "Meeting notes" and len(empty["blocks"]) >= 2)

    print("== Slack: posting ==")
    hook = SlackHook()
    slack.post(HOOK, msg, transport=httpx.MockTransport(hook))
    req = hook.requests[0]
    check("POSTs JSON to the webhook link",
          req.method == "POST" and str(req.url) == HOOK
          and req.headers["content-type"].startswith("application/json"))
    check("the body is the message, intact", hook.payloads()[0] == msg)

    for status, body, words in ((404, "no_service", "doesn't recognise"),
                                (404, "channel_not_found", "no longer exists"),
                                (410, "channel_is_archived", "archived"),
                                (403, "invalid_token", "rejected"),
                                (400, "invalid_payload", "invalid_payload"),
                                (500, "boom", "500")):
        try:
            slack.post(HOOK, msg, transport=httpx.MockTransport(SlackHook([(status, body, {})])))
            err = ""
        except slack.SlackError as e:
            err = str(e)
        check(f"{status} {body}: a readable reason", words in err)

    waits = []
    hook = SlackHook([(429, "rate_limited", {"Retry-After": "2"}), (200, "ok", {})])
    slack.post(HOOK, msg, transport=httpx.MockTransport(hook), sleep=waits.append)
    check("429: waits Retry-After, then posts", waits == [2.0] and len(hook.requests) == 2)

    print("== Slack: posts automatically, once, when switched on ==")
    repo = new_repo()
    m = make_meeting(repo)
    cfg = Config()
    cfg.slack_webhook_url = HOOK
    hook = SlackHook()
    real = slack.post_meeting
    slack.post_meeting = lambda url, mt, project="", transport=None: real(
        url, mt, project=project, transport=httpx.MockTransport(hook))
    cfg.notion_auto_sync = False
    try:
        processing.fire_integrations(repo, m.id, cfg, lambda _m: None)
        check("off by default: nothing posted", hook.requests == [])
        cfg.slack_auto_post = True
        said = []
        processing.fire_integrations(repo, m.id, cfg, said.append)
        check("on: posted", len(hook.requests) == 1 and "Posted to Slack" in said)
        check("and remembered", bool(repo.get(m.id).slack_posted_at))
        processing.fire_integrations(repo, m.id, cfg, said.append)
        check("a Re-summarise doesn't post it again", len(hook.requests) == 1)
        bare = repo.create(date_text="d", date_iso="2026-12-08", attendees=[])
        processing.fire_integrations(repo, bare.id, cfg, said.append)
        check("a meeting without notes is never posted", len(hook.requests) == 1)
        hook.answers = [(404, "no_service", {})]
        other = make_meeting(repo)
        said.clear()
        processing.fire_integrations(repo, other.id, cfg, said.append)
        check("a failure is reported, not raised",
              any(s.startswith("Slack:") for s in said) and not repo.get(other.id).slack_posted_at)
    finally:
        slack.post_meeting = real
        repo.close()


# ===================================================================== Notion ==

class NotionServer:
    """A small fake of the Notion API: one database with one data source."""

    def __init__(self, *, properties=None, db_status=200, fail_append_after=None,
                 rate_limit_once=False):
        self.requests = []
        self.pages = {}       # id -> {"parent": ..., "in_trash": bool, "children": [...], "props": ...}
        self.blocks = {}      # block id -> children list
        self.patches = []
        self.db_status = db_status
        self.fail_append_after = fail_append_after
        self.appends = 0
        self.rate_limit_once = rate_limit_once
        self.properties = properties or {
            "Name": {"id": "title", "name": "Name", "type": "title", "title": {}},
            "Date": {"id": "d", "name": "Date", "type": "date", "date": {}},
            "Created": {"id": "c", "name": "Created", "type": "date", "date": {}},
            "Attendees": {"id": "a", "name": "Attendees", "type": "multi_select"},
            "Status": {"id": "s", "name": "Status", "type": "select"},
        }
        self._n = 0

    def _id(self):
        self._n += 1
        return f"{self._n:08d}-0000-0000-0000-000000000000"

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        body = json.loads(request.content) if request.content else None
        if self.rate_limit_once:
            self.rate_limit_once = False
            return httpx.Response(429, json={"code": "rate_limited", "message": "slow down"},
                                  headers={"Retry-After": "3"})
        if request.headers.get("authorization") != "Bearer secret_tok":
            return httpx.Response(401, json={"code": "unauthorized", "message": "API token is invalid."})
        if request.method == "GET" and path == f"/v1/databases/{DB_UUID}":
            if self.db_status != 200:
                return httpx.Response(self.db_status, json={"code": "object_not_found", "message": "nope"})
            return httpx.Response(200, json={"object": "database", "id": DB_UUID,
                                             "title": [{"plain_text": "Meetings"}],
                                             "data_sources": [{"id": DS_ID, "name": "Meetings"}]})
        if request.method == "GET" and path == f"/v1/data_sources/{DS_ID}":
            return httpx.Response(200, json={"object": "data_source", "id": DS_ID,
                                             "properties": self.properties})
        if request.method == "GET" and path.startswith("/v1/data_sources/"):
            return httpx.Response(404, json={"code": "object_not_found", "message": "nope"})
        if request.method == "POST" and path == "/v1/pages":
            pid = self._id()
            self.pages[pid] = {"parent": body["parent"], "in_trash": False,
                               "props": body["properties"]}
            self.blocks[pid] = list(body.get("children") or [])
            return httpx.Response(200, json={"object": "page", "id": pid,
                                             "url": f"https://www.notion.so/{pid.replace('-', '')}"})
        m = re.fullmatch(r"/v1/pages/([\w-]+)", path)
        if m and request.method == "GET":
            page = self.pages.get(m.group(1))
            if page is None:
                return httpx.Response(404, json={"code": "object_not_found", "message": "gone"})
            parent = dict(page["parent"], database_id=DB_UUID)
            return httpx.Response(200, json={"object": "page", "id": m.group(1),
                                             "in_trash": page["in_trash"], "parent": parent})
        if m and request.method == "PATCH":
            self.patches.append(body)
            if body.get("erase_content"):
                self.blocks[m.group(1)] = []
            self.pages[m.group(1)]["props"] = body.get("properties")
            return httpx.Response(200, json={"object": "page", "id": m.group(1)})
        m = re.fullmatch(r"/v1/blocks/([\w-]+)/children", path)
        if m and request.method == "PATCH":
            self.appends += 1
            if self.fail_append_after is not None and self.appends > self.fail_append_after:
                return httpx.Response(400, json={"code": "validation_error", "message": "bad block"})
            kids = body["children"]
            assert len(kids) <= 100, "more than 100 children in one request"
            made = []
            for k in kids:
                bid = self._id()
                made.append(dict(k, id=bid))
                self.blocks.setdefault(bid, [])
            self.blocks.setdefault(m.group(1), []).extend(made)
            return httpx.Response(200, json={"object": "list", "results": made})
        return httpx.Response(400, json={"code": "validation_error", "message": f"unexpected {path}"})


def _text_of(block):
    kind = block["type"]
    return "".join(t["text"]["content"] for t in block[kind].get("rich_text", []))


def test_notion() -> None:
    print("== Notion: database links ==")
    url = f"https://www.notion.so/acme/Meetings-{DB_ID}?v=fedcba9876543210fedcba9876543210"
    check("a database link (the ?v= view is ignored)", notion.parse_database_id(url) == DB_UUID)
    check("a bare id", notion.parse_database_id(DB_ID) == DB_UUID)
    check("a dashed id", notion.parse_database_id(DB_UUID.upper()) == DB_UUID)
    check("junk", notion.parse_database_id("not a link") == "")

    print("== Notion: rich text within Notion's limits ==")
    rt = notion.rich_text("Plan **$49** now")
    check("bold runs become bold annotations",
          [t["text"]["content"] for t in rt] == ["Plan ", "$49", " now"]
          and rt[1]["annotations"] == {"bold": True} and "annotations" not in rt[0])
    long = notion.rich_text("z" * 4500)
    check("long text split into ≤2000-character items",
          [len(t["text"]["content"]) for t in long] == [2000, 2000, 500])
    many = notion.rich_text(" ".join(f"**b{i}**" for i in range(150)))
    check("over 100 runs: at most 100 items, every word kept",
          len(many) <= 100 and all(f"b{i}" in "".join(t["text"]["content"] for t in many)
                                   for i in range(150)))

    print("== Notion: the page body ==")
    blocks = notion.build_blocks(NOTES, agenda="Pricing\nLaunch date", meta_line="8th December 2026")
    kinds = [b["type"] for b in blocks]
    check("meta, summary, agenda, action items, topics in order",
          kinds[:2] == ["paragraph", "paragraph"] and "heading_2" in kinds and "to_do" in kinds
          and kinds[-1] == "bulleted_list_item")
    todos = [b for b in blocks if b["type"] == "to_do"]
    check("one to-do per action item, ticked when done",
          len(todos) == 3 and [t["to_do"]["checked"] for t in todos] == [False, True, False])
    check("owner and due date on the to-do",
          "Ana" in _text_of(todos[0]) and "due" in _text_of(todos[0]))
    check("a suggestion says so", "(suggested)" in _text_of(todos[2]))
    check("headings come from the topics",
          any(b["type"] == "heading_2" and _text_of(b) == "Pricing" for b in blocks))

    print("== Notion: a new page ==")
    srv = NotionServer()
    mock = httpx.MockTransport(srv)
    many_notes = dict(NOTES, sections=[{"heading": f"T{i}", "bullets": [f"b{j}" for j in range(20)]}
                                       for i in range(12)])
    sent = notion.send_meeting("secret_tok", url, title="Pricing **review**", notes=many_notes,
                               date_start="2026-12-08", attendees=["Smith, Jane", "Ben", "ben"],
                               transport=mock)
    page = srv.pages[sent.page_id]
    first = srv.requests[0]
    check("sends the pinned Notion-Version and the secret",
          first.headers["notion-version"] == notion.VERSION
          and first.headers["authorization"] == "Bearer secret_tok")
    check("created under the database's data source",
          page["parent"] == {"type": "data_source_id", "data_source_id": DS_ID} and sent.created)
    check("title in the title property, without Markdown",
          _text_of({"type": "x", "x": {"rich_text": page["props"]["Name"]["title"]}}) == "Pricing review")
    check("date in the property named Date (not Created)",
          page["props"]["Date"] == {"date": {"start": "2026-12-08"}} and "Created" not in page["props"])
    check("attendees as multi-select: no commas, no duplicates",
          page["props"]["Attendees"] == {"multi_select": [{"name": "Smith  Jane"}, {"name": "Ben"}]})
    check("untouched properties are left alone", "Status" not in page["props"])
    total = len(notion.build_blocks(many_notes))
    check(f"all {total} blocks written, 100 at most per request",
          total > 200 and len(srv.blocks[sent.page_id]) == total)
    check("page link returned", sent.url.startswith("https://www.notion.so/"))

    print("== Notion: update in place ==")
    srv.requests.clear()
    again = notion.send_meeting("secret_tok", url, title="Pricing review v2", notes=NOTES,
                                page_id=sent.page_id, transport=mock)
    check("same page, not a new one", again.page_id == sent.page_id and not again.created)
    check("properties updated and old body erased in one PATCH",
          srv.patches[-1]["erase_content"] is True and "Name" in srv.patches[-1]["properties"])
    check("the body is the latest notes only",
          len(srv.blocks[sent.page_id]) == len(notion.build_blocks(NOTES)))

    srv.pages[sent.page_id]["in_trash"] = True
    fresh = notion.send_meeting("secret_tok", url, title="t", notes=NOTES,
                                page_id=sent.page_id, transport=mock)
    check("a page in the trash is replaced by a new one",
          fresh.created and fresh.page_id != sent.page_id)
    gone = notion.send_meeting("secret_tok", url, title="t", notes=NOTES,
                               page_id="99999999-0000-0000-0000-000000000000", transport=mock)
    check("a deleted page is replaced by a new one", gone.created)

    print("== Notion: transcript under a toggle ==")
    lines = "\n".join(f"[{i:02d}:00] Me: " + "word " * 30 for i in range(1500))
    srv2 = NotionServer()
    t_sent = notion.send_meeting("secret_tok", DB_ID, title="t", notes=NOTES, transcript=lines,
                                 transport=httpx.MockTransport(srv2))
    top = srv2.blocks[t_sent.page_id]
    toggle = [b for b in top if b["type"] == "toggle"]
    check("one Transcript toggle at the end", len(toggle) == 1 and top[-1]["type"] == "toggle")
    inside = srv2.blocks[toggle[0]["id"]]
    joined = "\n".join(_text_of(b) for b in inside)
    check("the whole transcript is inside it, each paragraph under the limit",
          joined == lines and all(len(_text_of(b)) <= 2000 for b in inside) and len(inside) > 100)

    print("== Notion: errors ==")
    def err_of(server, token="secret_tok", database=url):
        try:
            notion.check(token, database, transport=httpx.MockTransport(server))
            return None
        except notion.NotionError as e:
            return e
    e = err_of(NotionServer(), token="wrong")
    check("bad secret: says to copy it again", e and e.status == 401 and "secret" in str(e))
    e = err_of(NotionServer(db_status=404))
    check("database not shared: says how to connect it",
          e and e.code == "object_not_found" and "Connections" in str(e))
    e = err_of(NotionServer(), database="nothing here")
    check("no database link", e and "link" in str(e))
    e = err_of(NotionServer(properties={"Notes": {"type": "rich_text"}}))
    check("no title property", e and "title" in str(e))
    target = notion.check("secret_tok", url, transport=httpx.MockTransport(NotionServer()))
    check("Test connection describes what gets filled",
          notion.describe(target) == "Connected to “Meetings”: title in “Name”, date in “Date”, "
                                     "attendees in “Attendees”")

    waits = []
    srv3 = NotionServer(rate_limit_once=True)
    notion.send_meeting("secret_tok", url, title="t", notes=NOTES,
                        transport=httpx.MockTransport(srv3), sleep=waits.append)
    check("429: waits Retry-After and carries on", waits == [3.0] and srv3.pages)

    srv4 = NotionServer(fail_append_after=0)
    try:
        notion.send_meeting("secret_tok", url, title="t", notes=many_notes,
                            transport=httpx.MockTransport(srv4))
        pid = None
    except notion.NotionError as e:
        pid = e.page_id
    check("page made but body failed: the error names the page, so a retry rewrites it",
          pid is not None and pid in srv4.pages)

    print("== Notion: added automatically, once, never overwritten ==")
    repo = new_repo()
    m = make_meeting(repo, calendar_event={"title": "Pricing", "start": "2026-12-08T10:00:00+11:00",
                                           "end": "2026-12-08T10:30:00+11:00"})
    cfg = Config()
    cfg.notion_token, cfg.notion_database_id = "secret_tok", url
    srv5 = NotionServer()
    real = notion.send_for_meeting
    notion.send_for_meeting = lambda *a, **k: real(*a, **dict(k, transport=httpx.MockTransport(srv5)))
    try:
        said = []
        processing.fire_integrations(repo, m.id, cfg, said.append)
        pid = repo.get(m.id).notion_page_id
        check("added on by default once connected", pid in srv5.pages and "Added to Notion" in said)
        check("calendar times go into the date property",
              srv5.pages[pid]["props"]["Date"]["date"] == {"start": "2026-12-08T10:00:00+11:00",
                                                           "end": "2026-12-08T10:30:00+11:00"})
        posts = len([r for r in srv5.requests if r.method == "POST"])
        processing.fire_integrations(repo, m.id, cfg, said.append)
        check("a Re-summarise never rewrites or duplicates the page",
              len([r for r in srv5.requests if r.method == "POST"]) == posts and not srv5.patches)
        cfg.notion_auto_sync = False
        other = make_meeting(repo)
        processing.fire_integrations(repo, other.id, cfg, said.append)
        check("switched off: nothing added", repo.get(other.id).notion_page_id is None)
    finally:
        notion.send_for_meeting = real
        repo.close()


# =================================================================== Calendar ==

SYD_TZ = """BEGIN:VTIMEZONE
TZID:Australia/Sydney
X-LIC-LOCATION:Australia/Sydney
BEGIN:STANDARD
TZOFFSETFROM:+1100
TZOFFSETTO:+1000
TZNAME:AEST
DTSTART:19700405T030000
RRULE:FREQ=YEARLY;BYMONTH=4;BYDAY=1SU
END:STANDARD
BEGIN:DAYLIGHT
TZOFFSETFROM:+1000
TZOFFSETTO:+1100
TZNAME:AEDT
DTSTART:19701004T020000
RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=1SU
END:DAYLIGHT
END:VTIMEZONE"""

GOOGLE = f"""BEGIN:VCALENDAR
PRODID:-//Google Inc//Google Calendar 70.9054//EN
VERSION:2.0
X-WR-CALNAME:me@example.com
X-WR-TIMEZONE:Australia/Sydney
{SYD_TZ}
BEGIN:VEVENT
UID:standup
DTSTART;TZID=Australia/Sydney:20250106T091500
DTEND;TZID=Australia/Sydney:20250106T093000
RRULE:FREQ=DAILY;BYDAY=MO,TU,WE,TH,FR
SUMMARY:Daily standup
ORGANIZER;CN=Olivia Org:mailto:olivia@acme.com
ATTENDEE;CN="Smith, Jane";PARTSTAT=ACCEPTED:mailto:jane@acme.com
ATTENDEE;CN=me@example.com;PARTSTAT=ACCEPTED:mailto:me@example.com
ATTENDEE;CN=bob.jones@acme.com;PARTSTAT=NEEDS-ACTION:mailto:bob.jones@acme.com
ATTENDEE;CN=Dave;PARTSTAT=DECLINED:mailto:dave@acme.com
ATTENDEE;CUTYPE=RESOURCE;CN=Room 4:mailto:c_123@resource.calendar.google.com
END:VEVENT
BEGIN:VEVENT
UID:sync
DTSTART;TZID=Australia/Sydney:20260303T100000
DTEND;TZID=Australia/Sydney:20260303T110000
RRULE:FREQ=WEEKLY;BYDAY=TU
EXDATE;TZID=Australia/Sydney:20260324T100000
SUMMARY:Weekly sync\\, Acme
END:VEVENT
BEGIN:VEVENT
UID:sync
RECURRENCE-ID;TZID=Australia/Sydney:20260331T100000
DTSTART;TZID=Australia/Sydney:20260401T140000
DTEND;TZID=Australia/Sydney:20260401T150000
SUMMARY:Weekly sync (moved)
END:VEVENT
BEGIN:VEVENT
UID:sync
RECURRENCE-ID;TZID=Australia/Sydney:20260414T100000
DTSTART;TZID=Australia/Sydney:20260414T100000
DTEND;TZID=Australia/Sydney:20260414T110000
STATUS:CANCELLED
SUMMARY:Weekly sync\\, Acme
END:VEVENT
BEGIN:VEVENT
UID:board
DTSTART;TZID=Australia/Sydney:20260113T150000
DTEND;TZID=Australia/Sydney:20260113T160000
RRULE:FREQ=MONTHLY;BYDAY=2TU;COUNT=4
SUMMARY:Board meeting
END:VEVENT
BEGIN:VEVENT
UID:monthend
DTSTART;TZID=Australia/Sydney:20260130T160000
DTEND;TZID=Australia/Sydney:20260130T163000
RRULE:FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1
SUMMARY:Month-end review
END:VEVENT
BEGIN:VEVENT
UID:drinks
DTSTART;TZID=Australia/Sydney:20260130T170000
DTEND;TZID=Australia/Sydney:20260130T180000
RRULE:FREQ=MONTHLY;BYDAY=-1FR;UNTIL=20260501T000000Z
SUMMARY:Last Friday drinks
END:VEVENT
BEGIN:VEVENT
UID:holiday
DTSTART;VALUE=DATE:20260406
DTEND;VALUE=DATE:20260407
SUMMARY:Easter Monday
END:VEVENT
BEGIN:VEVENT
UID:offsite
DTSTART;TZID=Australia/Sydney:20260407T090000
DTEND;TZID=Australia/Sydney:20260407T180000
SUMMARY:Offsite
END:VEVENT
BEGIN:VEVENT
UID:declined
DTSTART;TZID=Australia/Sydney:20260407T120000
DTEND;TZID=Australia/Sydney:20260407T123000
SUMMARY:Declined thing
ATTENDEE;CN=me@example.com;PARTSTAT=DECLINED:mailto:me@example.com
END:VEVENT
BEGIN:VEVENT
UID:folded
DTSTART:20260407T030000Z
DURATION:PT45M
SUMMARY:Planning for the
  next quarter
DESCRIPTION:Join: https://zoom.us/j/1
END:VEVENT
BEGIN:VEVENT
UID:floating
DTSTART:20260407T130000
DTEND:20260407T133000
SUMMARY:Floating lunch
END:VEVENT
END:VCALENDAR
""".replace("\n", "\r\n")

OUTLOOK = """BEGIN:VCALENDAR
METHOD:PUBLISH
PRODID:Microsoft Exchange Server 2010
VERSION:2.0
X-WR-CALNAME:Calendar
BEGIN:VTIMEZONE
TZID:AUS Eastern Standard Time
BEGIN:STANDARD
DTSTART:16010101T030000
TZOFFSETFROM:+1100
TZOFFSETTO:+1000
RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=1SU;BYMONTH=4
END:STANDARD
BEGIN:DAYLIGHT
DTSTART:16010101T020000
TZOFFSETFROM:+1000
TZOFFSETTO:+1100
RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=1SU;BYMONTH=10
END:DAYLIGHT
END:VTIMEZONE
BEGIN:VEVENT
UID:outlook-1
DTSTART;TZID=AUS Eastern Standard Time:20260303T100000
DTEND;TZID=AUS Eastern Standard Time:20260303T103000
RRULE:FREQ=WEEKLY;UNTIL=20260428T000000Z;INTERVAL=1;BYDAY=TU;WKST=SU
SUMMARY:Client catch-up
END:VEVENT
END:VCALENDAR
"""


def _utc(*a):
    return dt.datetime(*a, tzinfo=UTC)


def _starts(cal, title):
    return [e.start.astimezone(UTC).replace(tzinfo=None) for e in cal.events if e.title == title]


def _calendar_checks(tag: str) -> None:
    ws, we = _utc(2026, 3, 1), _utc(2026, 5, 31)
    cal = cf.parse(GOOGLE, window_start=ws, window_end=we)
    check(f"[{tag}] calendar name and owner", cal.name == "me@example.com" and cal.owner == "me@example.com")

    standups = _starts(cal, "Daily standup")
    check(f"[{tag}] weekday standup: none on weekends",
          all(s.replace(tzinfo=UTC).astimezone(dt.timezone(dt.timedelta(hours=10))).weekday() < 5
              for s in standups))
    check(f"[{tag}] 9:15 Sydney is 22:15 UTC under daylight saving (10 March)",
          dt.datetime(2026, 3, 9, 22, 15) in standups)
    check(f"[{tag}] and 23:15 UTC once it ends on 5 April (7 April)",
          dt.datetime(2026, 4, 6, 23, 15) in standups)

    syncs = _starts(cal, "Weekly sync, Acme")
    check(f"[{tag}] escaped comma in the title, weekly occurrences",
          dt.datetime(2026, 3, 2, 23, 0) in syncs and dt.datetime(2026, 3, 9, 23, 0) in syncs)
    check(f"[{tag}] EXDATE removes 24 March", dt.datetime(2026, 3, 23, 23, 0) not in syncs)
    check(f"[{tag}] the 31 March one moved to 1 April 2pm with its new title",
          dt.datetime(2026, 3, 30, 23, 0) not in syncs
          and _starts(cal, "Weekly sync (moved)") == [dt.datetime(2026, 4, 1, 3, 0)])
    check(f"[{tag}] the cancelled 14 April one is gone, 21 April is back",
          dt.datetime(2026, 4, 14, 0, 0) not in syncs and dt.datetime(2026, 4, 21, 0, 0) in syncs)

    check(f"[{tag}] second Tuesday, COUNT=4: ends with 14 April",
          _starts(cal, "Board meeting") == [dt.datetime(2026, 3, 10, 4, 0),
                                            dt.datetime(2026, 4, 14, 5, 0)])
    check(f"[{tag}] last weekday of the month (BYSETPOS=-1)",
          _starts(cal, "Month-end review") == [dt.datetime(2026, 3, 31, 5, 0),
                                               dt.datetime(2026, 4, 30, 6, 0),
                                               dt.datetime(2026, 5, 29, 6, 0)])
    check(f"[{tag}] last Friday, until 1 May (UTC)",
          _starts(cal, "Last Friday drinks") == [dt.datetime(2026, 3, 27, 6, 0),
                                                 dt.datetime(2026, 4, 24, 7, 0)])
    titles = {e.title for e in cal.events}
    check(f"[{tag}] all-day events aren't meetings", "Easter Monday" not in titles)
    check(f"[{tag}] events the owner declined are left out", "Declined thing" not in titles)
    check(f"[{tag}] a folded line is unfolded",
          "Planning for the next quarter" in titles)
    folded = next(e for e in cal.events if e.uid == "folded")
    check(f"[{tag}] DURATION sets the end", folded.end - folded.start == dt.timedelta(minutes=45))
    floating = next(e for e in cal.events if e.uid == "floating")
    check(f"[{tag}] a floating time uses the calendar's own zone",
          floating.start.astimezone(UTC).replace(tzinfo=None) == dt.datetime(2026, 4, 7, 3, 0))

    stand = next(e for e in cal.events if e.uid == "standup")
    check(f"[{tag}] attendees: names cleaned, owner/declined/rooms dropped, organizer added",
          stand.attendees == ["Olivia Org", "Jane Smith", "Bob Jones"])

    out = cf.parse(OUTLOOK, window_start=ws, window_end=we)
    check(f"[{tag}] Outlook's Windows zone name, across the DST change, up to UNTIL",
          _starts(out, "Client catch-up") == [
              dt.datetime(2026, 3, 2, 23, 0), dt.datetime(2026, 3, 9, 23, 0),
              dt.datetime(2026, 3, 16, 23, 0), dt.datetime(2026, 3, 23, 23, 0),
              dt.datetime(2026, 3, 30, 23, 0), dt.datetime(2026, 4, 7, 0, 0),
              dt.datetime(2026, 4, 14, 0, 0), dt.datetime(2026, 4, 21, 0, 0),
              dt.datetime(2026, 4, 28, 0, 0)])  # UNTIL is inclusive


def test_calendar() -> None:
    print("== Calendar: links ==")
    check("webcal:// becomes https://",
          cf.normalize_url("webcal://p01-caldav.icloud.com/published/2/x") ==
          "https://p01-caldav.icloud.com/published/2/x")
    for bad in ("", "ftp://x/y.ics", "calendar.google.com/x.ics"):
        try:
            cf.normalize_url(bad)
            ok = False
        except cf.CalendarError:
            ok = True
        check(f"refused: {bad or '(blank)'}", ok)

    print("== Calendar: recurrence rules ==")
    r = cf.parse_rrule("FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,TH;WKST=SU;COUNT=5")
    got = list(cf.iter_rrule(dt.datetime(2026, 1, 6, 9, 0), r))
    check("every other week on Tue and Thu, COUNT counts DTSTART",
          [d.date() for d in got] == [dt.date(2026, 1, 6), dt.date(2026, 1, 8), dt.date(2026, 1, 20),
                                      dt.date(2026, 1, 22), dt.date(2026, 2, 3)])
    r = cf.parse_rrule("FREQ=MONTHLY;BYMONTHDAY=31")
    got = list(cf.iter_rrule(dt.datetime(2026, 1, 31, 9, 0), r, stop_after=dt.datetime(2026, 7, 31)))
    check("the 31st skips shorter months",
          [d.month for d in got] == [1, 3, 5, 7])
    r = cf.parse_rrule("FREQ=YEARLY;BYMONTH=10;BYDAY=1SU")
    got = list(cf.iter_rrule(dt.datetime(1970, 10, 4, 2, 0), r, skip_to=dt.datetime(2026, 1, 1),
                             stop_after=dt.datetime(2027, 12, 31)))
    check("skipping ahead still lands on the first Sunday of October",
          dt.datetime(2026, 10, 4, 2, 0) in got and dt.datetime(2027, 10, 3, 2, 0) in got)
    check("unsupported frequencies are ignored, not guessed",
          cf.parse_rrule("FREQ=HOURLY;INTERVAL=2") is None)

    print("== Calendar: parsing (system time zone database) ==")
    _calendar_checks("system tz")
    print("== Calendar: parsing (the feed's own VTIMEZONE, as on Windows) ==")
    real_zone = cf._system_zone
    cf._system_zone = lambda _name: None
    try:
        _calendar_checks("VTIMEZONE")
    finally:
        cf._system_zone = real_zone

    print("== Calendar: which meeting is on now ==")
    def ev(title, h0, m0, h1, m1, people=("A", "B"), busy=True):
        return cf.Event(uid=title, title=title, start=_utc(2026, 12, 9, h0, m0),
                        end=_utc(2026, 12, 9, h1, m1), attendees=list(people), busy=busy)
    ten = ev("Ten", 10, 0, 11, 0)
    eleven = ev("Eleven", 11, 0, 11, 30)
    focus = ev("Focus", 9, 0, 12, 0, people=())
    workday = ev("Working day", 8, 0, 17, 0)
    events = [ten, eleven, focus, workday]
    check("under way", cf.pick_current(events, _utc(2026, 12, 9, 10, 20)) is ten)
    check("at 10:58 the 11:00 meeting wins over the one ending",
          cf.pick_current(events, _utc(2026, 12, 9, 10, 58)) is eleven)
    check("offered 10 minutes early", cf.pick_current([eleven], _utc(2026, 12, 9, 10, 51)) is eleven)
    check("not 11 minutes early", cf.pick_current([eleven], _utc(2026, 12, 9, 10, 49)) is None)
    check("a meeting with people beats a solo block",
          cf.pick_current([focus, ten], _utc(2026, 12, 9, 10, 5)) is ten)
    check("a nine-hour block is never offered",
          cf.pick_current([workday], _utc(2026, 12, 9, 12, 30)) is None)
    check("an event already recorded is skipped",
          cf.pick_current(events, _utc(2026, 12, 9, 10, 20), exclude={ten.key}) is focus)
    a, b = types.SimpleNamespace(events=[ten, eleven]), types.SimpleNamespace(events=[ten])
    check("the same meeting on two calendars is listed once", len(cf.merge([a, b])) == 2)

    print("== Calendar: fetching ==")
    def serve(status, body, ctype="text/calendar"):
        return httpx.MockTransport(lambda req: httpx.Response(status, text=body,
                                                              headers={"content-type": ctype}))
    text = cf.fetch("webcal://example.com/cal.ics", transport=serve(200, GOOGLE))
    check("reads the feed", "BEGIN:VCALENDAR" in text)
    for status, body, words in ((404, "", "Nothing was found"), (403, "", "refused"),
                                (200, "<html>Sign in</html>", "didn't return a calendar")):
        try:
            cf.fetch("https://example.com/cal.ics", transport=serve(status, body, "text/html"))
            err = ""
        except cf.CalendarError as e:
            err = str(e)
        check(f"{status}: {words}", words in err)
    cal = cf.load("https://outlook.office365.com/owa/calendar/x/calendar.ics",
                  now=_utc(2026, 3, 10), transport=serve(200, OUTLOOK.replace(
                      "X-WR-CALNAME:Calendar\n", "")))
    check("a feed without a name is named after its host",
          cal.name == "outlook.office365.com" and all(e.calendar == cal.name for e in cal.events))


# =================================================================== pipeline ==

def test_titles() -> None:
    print("== a recording started from the calendar keeps the event's name ==")
    repo = new_repo()
    m = repo.create(date_text="d", date_iso="2026-12-08", attendees=["Ana"], title="Weekly sync",
                    calendar_event={"uid": "u", "title": "Weekly sync", "keep_title": True})
    m = repo.get(m.id)
    check("title and event are stored", m.title == "Weekly sync"
          and m.calendar_event["uid"] == "u")
    check("the event's name wins over the AI's",
          processing.summary_title(m, "AI title") == "Weekly sync")
    m2 = repo.create(date_text="d", date_iso="2026-12-08", attendees=[],
                     calendar_event={"uid": "u", "title": "Weekly sync", "keep_title": False})
    check("with the option off the AI's title is used",
          processing.summary_title(repo.get(m2.id), "AI title") == "AI title")
    m3 = repo.create(date_text="d", date_iso="2026-12-08", attendees=[])
    check("and for a meeting not from the calendar",
          processing.summary_title(repo.get(m3.id), "AI title") == "AI title")
    repo.update(m3.id, calendar_event={"title": "x"})
    check("calendar_event round-trips as a dict", repo.get(m3.id).calendar_event == {"title": "x"})
    repo.close()


# ========================================================================= UI ==

def _wait(app, worker, timeout=10.0):
    if worker is not None:
        worker.wait(int(timeout * 1000))
    for _ in range(30):
        app.processEvents()
        time.sleep(0.005)


def _live_feed(now: dt.datetime) -> str:
    def stamp(t):
        return t.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    return "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", "X-WR-CALNAME:Work",
        "BEGIN:VEVENT", "UID:live-1", f"DTSTART:{stamp(now - dt.timedelta(minutes=5))}",
        f"DTEND:{stamp(now + dt.timedelta(minutes=25))}", "SUMMARY:Design review",
        "ATTENDEE;CN=Priya Patel:mailto:priya@acme.com",
        "ATTENDEE;CN=Sam Lee:mailto:sam@acme.com", "END:VEVENT",
        "BEGIN:VEVENT", "UID:later-1", f"DTSTART:{stamp(now + dt.timedelta(hours=3))}",
        f"DTEND:{stamp(now + dt.timedelta(hours=3, minutes=30))}", "SUMMARY:Later sync",
        "ATTENDEE;CN=Kim:mailto:kim@acme.com", "END:VEVENT",
        "END:VCALENDAR", ""])


def test_ui() -> None:
    from PySide6.QtWidgets import QApplication

    from meeting_notes.audio import writer
    from meeting_notes.audio.devices import AudioDevice
    from meeting_notes.ui import page_record
    from meeting_notes.ui.calendar_service import CalendarService
    from meeting_notes.ui.page_detail import DetailPage
    from meeting_notes.ui.page_integrations import IntegrationsPage
    from meeting_notes.ui.theme_controller import ThemeController

    app = QApplication.instance() or QApplication([])
    now = dt.datetime.now(UTC)
    feed_url = "https://calendar.example.com/private/basic.ics"
    feed = _live_feed(now)
    cal_transport = httpx.MockTransport(lambda req: httpx.Response(200, text=feed))

    class _Shell:
        def __init__(self, cfg):
            self.calendar = CalendarService(cfg, transport=cal_transport)
            self.opened, self.integrations_shown = [], 0

        def set_recording(self, _a):
            return None

        def notify_data_changed(self):
            return None

        def open_meeting(self, mid):
            self.opened.append(mid)

        def show_home(self):
            return None

        def show_integrations(self):
            self.integrations_shown += 1

    class _Recorder:
        def __init__(self, **kw):
            self.running, self.started_at = False, time.monotonic()
            self.mic_level = self.them_level = 0.0
            self.write_error = self.capture_warning = None
            self.spool_dir = kw.get("spool_dir")

        elapsed = 1.0

        def start(self):
            self.running = True

        def stop(self):
            self.running = False
            return types.SimpleNamespace(duration_secs=60.0)

    cfg = Config()
    cfg.overlay_enabled = False
    cfg.capture_screen = False
    cfg.auto_transcribe = False
    cfg.call_detect_enabled = False
    theme = ThemeController(cfg)
    repo = new_repo()
    shell = _Shell(cfg)

    print("== Record page: no calendar, no strip ==")
    mic = AudioDevice(0, "Mic", 1, 48000, False, True)
    them = AudioDevice(-1, "System audio", 2, 48000, True, True)
    saved = (page_record.dev.list_input_devices, page_record.dev.list_loopback_devices,
             page_record.DualStreamRecorder, page_record.ensure_capture_permissions,
             writer.finalize_recording)
    page_record.dev.list_input_devices = lambda: [mic]
    page_record.dev.list_loopback_devices = lambda: [them]
    page_record.DualStreamRecorder = _Recorder
    page_record.ensure_capture_permissions = lambda *_a: None
    writer.finalize_recording = lambda spool, audio_dir: None
    try:
        page = page_record.RecordPage(shell, repo, cfg, theme)
        page.on_shown()
        check("hidden with no calendars", page.cal_strip.isHidden())

        print("== Record page: the meeting on now fills in the form ==")
        cfg.calendar_feeds = [{"url": feed_url, "name": "Work"}]
        shell.calendar.refresh()
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not shell.calendar.events():
            app.processEvents()
            time.sleep(0.01)
        check("the service read the feed", [e.title for e in shell.calendar.events()]
              == ["Design review", "Later sync"])
        page.on_shown()
        check("attendees filled from the event", page.attendees.text() == "Priya Patel, Sam Lee")
        check("the strip names it", not page.cal_strip.isHidden()
              and "Design review" in page.cal_text.text())
        check("a calendar fill still counts as an untouched form", page._idle_and_untouched())

        print("== Record page: the user's own typing is never replaced ==")
        page._pick_calendar_event(None)
        check("Not from my calendar clears what it filled",
              page.attendees.text() == "" and page._cal_event is None)
        page.on_shown()
        check("and it isn't filled in again", page.attendees.text() == "")
        check("the strip says so and still lets you pick one",
              page.cal_text.text() == "Not linked to a calendar event."
              and page.cal_pick_btn.text() == "Pick a meeting")
        page._cal_dismissed.clear()
        page.attendees.setText("Zoe")  # typed before the calendar had a say
        page.on_shown()
        check("typed names are left alone", page.attendees.text() == "Zoe")
        check("and the meeting on now is offered", "On now: Design review" in page.cal_text.text()
              and not page.cal_use_btn.isHidden())
        page._use_suggested_event()
        check("Use adds the event's people to typed names",
              page.attendees.text() == "Zoe, Priya Patel, Sam Lee")

        print("== Record page: the recording takes the event's name ==")
        page._start()
        mid = page.meeting_id
        m = repo.get(mid)
        check("named after the event", m.title == "Design review")
        check("the event is stored on the meeting",
              m.calendar_event["uid"] == "live-1" and m.calendar_event["keep_title"] is True)
        check("while recording the strip says what's recorded",
              "Recording Design review" in page.cal_text.text() and page.cal_pick_btn.isHidden())
        page._toggle()
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and page._saving:
            app.processEvents()
            time.sleep(0.01)
        page.on_shown()
        check("after stopping, the same event isn't filled in again",
              page.attendees.text() == "" and page._cal_event is None)
        check("the call prompt won't offer it either",
              shell.calendar.current_event(exclude=page.calendar_used()) is None)
        page._fill_calendar_menu()
        labels = [a.text() for a in page.cal_menu.actions()]
        check("Change lists today's meetings",
              any("Design review" in t for t in labels) or any("Later sync" in t for t in labels))

        cfg.calendar_use_title = False
        later = next(e for e in shell.calendar.events() if e.title == "Later sync")
        page._pick_calendar_event(later)
        page._start()
        m2 = repo.get(page.meeting_id)
        check("with the title option off, the AI names it later",
              not m2.title and m2.calendar_event["keep_title"] is False)
        page._toggle()
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and page._saving:
            app.processEvents()
            time.sleep(0.01)
    finally:
        (page_record.dev.list_input_devices, page_record.dev.list_loopback_devices,
         page_record.DualStreamRecorder, page_record.ensure_capture_permissions,
         writer.finalize_recording) = saved

    print("== Meeting page: Send to ==")
    cfg2 = Config()
    m = make_meeting(repo)
    dshell = _Shell(cfg2)
    dpage = DetailPage(dshell, repo, cfg2, theme)
    dpage.load(m.id)
    check("Send to is enabled for a meeting with notes", dpage.send_btn.isEnabled())
    check("Todoist, Slack and Notion are on the menu",
          [a.text() for a in dpage.send_menu.actions()][:3] ==
          ["Action items to Todoist", "Post to Slack", "Add to Notion"])
    check("no Notion page yet: nothing to open", not dpage.act_open_notion.isVisible())
    asked = []
    dpage._not_connected = lambda name, how: asked.append(name)
    dpage._send_slack()
    dpage._send_notion()
    check("not connected: says so instead of failing", asked == ["Slack", "Notion"])

    hook = SlackHook()
    srv = NotionServer()
    real_post, real_send = slack.post_meeting, notion.send_for_meeting
    slack.post_meeting = lambda url, mt, project="", transport=None: real_post(
        url, mt, project=project, transport=httpx.MockTransport(hook))
    notion.send_for_meeting = lambda *a, **k: real_send(*a, **dict(k, transport=httpx.MockTransport(srv)))
    try:
        cfg2.slack_webhook_url = HOOK
        cfg2.notion_token, cfg2.notion_database_id = "secret_tok", DB_ID
        dpage._send_slack()
        _wait(app, dpage._slack_worker)
        check("posted to Slack", len(hook.requests) == 1 and repo.get(m.id).slack_posted_at)
        check("the menu now offers to post again", dpage.act_slack.text() == "Post to Slack again")
        dpage._send_notion()
        _wait(app, dpage._notion_worker)
        pid = repo.get(m.id).notion_page_id
        check("added to Notion", pid in srv.pages and dpage.status_label.text() == "Added to Notion.")
        check("the menu now offers Update and Open",
              dpage.act_notion.text() == "Update in Notion" and dpage.act_open_notion.isVisible())
        dpage._send_notion(confirm_replace=False)
        _wait(app, dpage._notion_worker)
        check("Update rewrites the same page",
              repo.get(m.id).notion_page_id == pid and len(srv.pages) == 1
              and dpage.status_label.text() == "Updated in Notion.")
        hook.answers = [(404, "no_service", {})]
        dpage._send_slack(confirm_again=False)
        _wait(app, dpage._slack_worker)
        check("a Slack failure shows why", "doesn't recognise" in dpage.status_label.text())
    finally:
        slack.post_meeting, notion.send_for_meeting = real_post, real_send

    print("== Integrations page ==")
    cfg3 = Config()
    ishell = _Shell(cfg3)
    ipage = IntegrationsPage(ishell, new_repo(), cfg3, theme)
    ipage.slack_url.setText(HOOK)
    ipage.slack_auto.setChecked(True)
    ipage.notion_token.setText("secret_tok")
    ipage.notion_db.setText(DB_ID)
    ipage.notion_auto.setChecked(False)
    ipage.notion_transcript.setChecked(True)
    ipage.cal_use_title.setChecked(False)
    ipage._save()
    back = Config.load()
    check("Slack settings saved", back.slack_webhook_url == HOOK and back.slack_auto_post)
    check("Notion settings saved",
          back.notion_token == "secret_tok" and back.notion_database_id == DB_ID
          and not back.notion_auto_sync and back.notion_include_transcript)
    check("calendar title option saved", back.calendar_use_title is False)
    ipage.slack_url.setText("https://example.com/hook")
    ipage._save()
    check("a link that isn't Slack's is flagged on save",
          "doesn't look like a Slack webhook" in ipage.slack_test_label.text())

    ipage._slack_transport = httpx.MockTransport(SlackHook())
    ipage.slack_url.setText(HOOK)
    ipage._test_slack()
    _wait(app, ipage._check_worker)
    check("Send test message reports success", ipage.slack_test_label.text().startswith("✓"))
    ipage._notion_transport = httpx.MockTransport(NotionServer())
    ipage._test_notion()
    _wait(app, ipage._check_worker)
    check("Test connection names the database",
          "Connected to “Meetings”" in ipage.notion_test_label.text())
    ipage._notion_transport = httpx.MockTransport(NotionServer(db_status=404))
    ipage._test_notion()
    _wait(app, ipage._check_worker)
    check("and explains a database that isn't shared",
          ipage.notion_test_label.text().startswith("✗") and "Connections" in ipage.notion_test_label.text())

    ipage._calendar_transport = cal_transport
    ipage.cal_url.setText("webcal://calendar.example.com/private/basic.ics")
    ipage._add_calendar()
    _wait(app, ipage._calendar_worker)
    check("Add calendar reads it and saves it",
          Config.load().calendar_feeds == [{"url": feed_url, "name": "Work"}])
    check("and says what's on today", ipage.cal_status.text().startswith("Added “Work”"))
    ipage.cal_url.setText(feed_url)
    ipage._add_calendar()
    check("the same calendar can't be added twice", "already connected" in ipage.cal_status.text())
    bad = httpx.MockTransport(lambda req: httpx.Response(404))
    ipage._calendar_transport = bad
    ipage.cal_url.setText("https://calendar.example.com/other.ics")
    ipage._add_calendar()
    _wait(app, ipage._calendar_worker)
    check("a broken link isn't added", len(Config.load().calendar_feeds) == 1
          and "Nothing was found" in ipage.cal_status.text())
    ipage._remove_calendar(feed_url)
    check("Remove takes it off", Config.load().calendar_feeds == [])
    repo.close()


def test_copy() -> None:
    print("== new copy has no em or en dashes ==")
    root = Path(__file__).resolve().parent.parent / "meeting_notes"
    for rel in ("integrations/slack.py", "integrations/notion.py", "integrations/calendar_feed.py",
                "ui/calendar_service.py", "ui/page_integrations.py"):
        text = (root / rel).read_text(encoding="utf-8")
        check(f"{rel}", "—" not in text and "–" not in text)


SECTIONS = {"slack": test_slack, "notion": test_notion, "calendar": test_calendar,
            "titles": test_titles, "ui": test_ui, "copy": test_copy}


if __name__ == "__main__":
    wanted = sys.argv[1:] or list(SECTIONS)
    for name in wanted:
        SECTIONS[name]()
    print("\nALL INTEGRATION TESTS PASSED")
