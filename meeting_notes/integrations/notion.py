"""Add meetings to a Notion database, one page per meeting.

The user makes an internal integration in Notion (its secret is the token),
connects it to their meetings database (the database's ••• menu, Connections)
and pastes the database's link into Integrations. Nothing goes through a
server: the notes go straight from this computer to Notion's API.

Each meeting becomes a page: the title property holds the meeting's title,
and when the database has them, a date property gets the meeting's date (its
calendar times when it came from the calendar) and an attendees property
(multi-select or text) gets the attendees. The body is the summary, action
items as to-do checkboxes, one heading per topic with its bullets, and
optionally the whole transcript under a toggle.

API notes, as of Notion-Version 2026-03-11 (the version pinned below):
- A database holds one or more data sources. Pages are created under a data
  source, and the property schema lives on the data source.
- A request may carry at most 100 children and a rich-text item at most 2000
  characters (100 items per array), so longer bodies are appended in batches
  and long text is split.
- `erase_content` on PATCH /pages clears a page's body so an update can write
  the latest notes into the same page (its URL, comments and any properties
  the user set by hand survive). It can't be undone through the API, so
  updates only ever happen when the user asks (Update in Notion), never in the
  background.
- 429 carries Retry-After in seconds.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Callable, Optional

import httpx

from ..util.dues import due_date_text

API = "https://api.notion.com/v1"
VERSION = "2026-03-11"

_MAX_CHILDREN = 100       # children per create/append request
_TEXT_MAX = 2000          # characters in one rich-text item
_RICH_MAX = 100           # items in one rich-text array
_TRANSCRIPT_CHUNK = 1900  # characters per transcript paragraph
_OPTION_MAX = 100         # multi-select option name length

_HEX32 = re.compile(r"([0-9a-fA-F]{32})")
_UUID = re.compile(r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})")

_DATE_NAMES = ("date", "meeting date", "when", "day", "held on")
_PEOPLE_RE = re.compile(r"attendee|participant|people|who|members", re.I)


class NotionError(RuntimeError):
    def __init__(self, message: str, *, code: str = "", status: int = 0,
                 page_id: Optional[str] = None):
        super().__init__(message)
        self.code = code
        self.status = status
        self.page_id = page_id  # set when a page exists but the body wasn't fully written


def parse_database_id(text: str) -> str:
    """The database id (dashed UUID) from a pasted Notion link or id, or "".

    A database link looks like notion.so/<workspace>/<Name>-<32 hex>?v=<view>.
    The ?v= part is the view, not the database, so it's dropped before the id
    is read from the path."""
    s = (text or "").strip()
    if not s:
        return ""
    s = s.split("?", 1)[0].split("#", 1)[0]
    m = _UUID.search(s)
    raw = m.group(1).replace("-", "") if m else None
    if raw is None:
        found = _HEX32.findall(s)
        raw = found[-1] if found else None
    if raw is None:
        return ""
    raw = raw.lower()
    return f"{raw[:8]}-{raw[8:12]}-{raw[12:16]}-{raw[16:20]}-{raw[20:]}"


def page_url(page_id: str) -> str:
    return f"https://www.notion.so/{(page_id or '').replace('-', '')}"


# ------------------------------------------------------------ rich text ----

def _chunks(text: str, size: int) -> list[str]:
    return [text[i:i + size] for i in range(0, len(text), size)] or [""]


def rich_text(text: str, *, bold: bool = False, italic: bool = False,
              color: str = "") -> list[dict]:
    """Rich text for `text`, turning **bold** into bold annotations and keeping
    within Notion's 2000-characters-per-item and 100-items limits."""
    text = text or ""
    spans: list[tuple[str, bool]] = []
    pos = 0
    for m in re.finditer(r"\*\*(.+?)\*\*", text):
        if m.start() > pos:
            spans.append((text[pos:m.start()], False))
        spans.append((m.group(1), True))
        pos = m.end()
    if pos < len(text):
        spans.append((text[pos:], False))
    items: list[dict] = []
    for content, strong in spans:
        for piece in _chunks(content, _TEXT_MAX):
            if not piece:
                continue
            ann = {}
            if bold or strong:
                ann["bold"] = True
            if italic:
                ann["italic"] = True
            if color:
                ann["color"] = color
            item = {"type": "text", "text": {"content": piece}}
            if ann:
                item["annotations"] = ann
            items.append(item)
    if len(items) > _RICH_MAX:
        # far more formatting runs than Notion allows: keep every word, drop the bold
        plain = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
        items = [{"type": "text", "text": {"content": p}}
                 for p in _chunks(plain, _TEXT_MAX)][:_RICH_MAX]
    return items


def _block(kind: str, rich: list[dict], **extra) -> dict:
    return {"object": "block", "type": kind, kind: {"rich_text": rich, **extra}}


# ----------------------------------------------------------------- body ----

def build_blocks(notes: Optional[dict], *, agenda: str = "", meta_line: str = "") -> list[dict]:
    """The page body for one meeting's notes (no transcript)."""
    notes = notes if isinstance(notes, dict) else {}
    blocks: list[dict] = []
    if meta_line:
        blocks.append(_block("paragraph", rich_text(meta_line, color="gray")))
    if (notes.get("summary") or "").strip():
        blocks.append(_block("paragraph", rich_text(notes["summary"].strip())))
    if (agenda or "").strip():
        blocks.append(_block("heading_2", rich_text("Agenda")))
        for para in [p for p in agenda.strip().split("\n") if p.strip()][:60]:
            blocks.append(_block("paragraph", rich_text(para.strip())))
    items = [a for a in (notes.get("action_items") or [])
             if isinstance(a, dict) and (a.get("task") or "").strip()]
    if items:
        blocks.append(_block("heading_2", rich_text("Action items")))
        for a in items:
            rich = rich_text(a["task"].strip())
            if a.get("owner"):
                rich += rich_text("  ·  ") + rich_text(str(a["owner"]), bold=True)
            due = due_date_text(a.get("due"))
            if due:
                rich += rich_text(f"  ·  due {due}")
            if not a.get("confirmed", True) and not a.get("done"):
                rich += rich_text("  (suggested)", italic=True, color="gray")
            blocks.append(_block("to_do", rich[:_RICH_MAX], checked=bool(a.get("done"))))
    for sec in notes.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        heading = (sec.get("heading") or "").strip()
        bullets = [b for b in (sec.get("bullets") or []) if isinstance(b, str) and b.strip()]
        if heading:
            blocks.append(_block("heading_2", rich_text(heading)))
        for b in bullets:
            blocks.append(_block("bulleted_list_item", rich_text(b.strip())))
    if not blocks:
        blocks.append(_block("paragraph", rich_text("No notes yet for this meeting.",
                                                    italic=True, color="gray")))
    return blocks


def transcript_paragraphs(transcript: str) -> list[dict]:
    """The transcript as paragraphs of whole lines, each under the item limit."""
    out, cur = [], ""
    for line in (transcript or "").splitlines():
        while len(line) > _TRANSCRIPT_CHUNK:
            if cur:
                out.append(cur)
                cur = ""
            out.append(line[:_TRANSCRIPT_CHUNK])
            line = line[_TRANSCRIPT_CHUNK:]
        candidate = f"{cur}\n{line}" if cur else line
        if len(candidate) > _TRANSCRIPT_CHUNK:
            out.append(cur)
            cur = line
        else:
            cur = candidate
    if cur.strip():
        out.append(cur)
    return [_block("paragraph", [{"type": "text", "text": {"content": p}}])
            for p in out if p.strip()]


# ------------------------------------------------------------------ http ----

def _friendly(status: int, code: str, message: str) -> str:
    if status == 401 or code == "unauthorized":
        return ("Notion rejected the integration secret. Copy it again from Notion "
                "(Settings, Connections, Develop or manage integrations).")
    if status == 404 or code == "object_not_found":
        return ("Earshot can't see that Notion database. Open the database in Notion, "
                "choose ••• then Connections, and add your Earshot integration.")
    if status == 403 or code == "restricted_resource":
        return ("The Earshot integration isn't allowed to do that. In Notion, give it "
                "Read, Update and Insert content capabilities.")
    if status == 429 or code == "rate_limited":
        return "Notion is limiting requests right now. Try again in a minute."
    if code == "validation_error":
        return f"Notion didn't accept the page: {message[:300]}"
    if status >= 500:
        return f"Notion is having trouble right now ({status}). Try again shortly."
    return f"Notion returned {status}: {message[:300]}"


class _Api:
    def __init__(self, token: str, *, transport=None, timeout: float = 25.0,
                 sleep: Callable[[float], None] = time.sleep):
        token = (token or "").strip()
        if not token:
            raise NotionError("No Notion integration secret is set. Add it in Settings, "
                              "Integrations.")
        self._sleep = sleep
        self._client = httpx.Client(
            base_url=API, transport=transport, timeout=timeout,
            headers={"Authorization": f"Bearer {token}", "Notion-Version": VERSION},
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    def call(self, method: str, path: str, body: Optional[dict] = None,
             params: Optional[dict] = None) -> dict:
        safe = method in ("GET", "DELETE")
        for attempt in range(4):
            try:
                r = self._client.request(method, path, json=body, params=params)
            except httpx.HTTPError as e:
                if safe and attempt < 3:
                    self._sleep(1.0 + attempt)
                    continue
                raise NotionError(f"Couldn't reach Notion: {e}") from e
            if r.status_code in (429, 529) or (safe and r.status_code in (502, 503, 504)):
                if attempt < 3:
                    try:
                        wait = float(r.headers.get("Retry-After") or (1 + attempt))
                    except ValueError:
                        wait = 1.0 + attempt
                    self._sleep(max(0.5, min(wait, 30.0)))
                    continue
            break
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code >= 400:
            code = data.get("code", "") if isinstance(data, dict) else ""
            message = data.get("message", "") if isinstance(data, dict) else ""
            raise NotionError(_friendly(r.status_code, code, message or r.text),
                              code=code, status=r.status_code)
        return data if isinstance(data, dict) else {}


# ---------------------------------------------------------------- target ----

@dataclass
class Target:
    """Where pages go, and which of the database's properties Earshot fills."""
    database_id: str
    data_source_id: str
    name: str
    title_prop: str
    date_prop: str = ""
    people_prop: str = ""
    people_type: str = ""   # "multi_select" | "rich_text"


def _plain_title(rich) -> str:
    try:
        return "".join((t.get("plain_text") or t.get("text", {}).get("content", "")) for t in rich)
    except (AttributeError, TypeError):
        return ""


def _pick_props(props: dict) -> tuple[str, str, str, str]:
    title = date = people = people_type = ""
    dates = []
    for name, p in (props or {}).items():
        kind = (p or {}).get("type") if isinstance(p, dict) else None
        if kind == "title" and not title:
            title = name
        elif kind == "date":
            dates.append(name)
        elif kind in ("multi_select", "rich_text") and not people and _PEOPLE_RE.search(name):
            people, people_type = name, kind
    preferred = [d for d in dates if d.strip().lower() in _DATE_NAMES]
    if preferred:
        date = preferred[0]
    elif len(dates) == 1:
        date = dates[0]  # the only date property: safe to use
    return title, date, people, people_type


def _resolve(api: _Api, database: str) -> Target:
    did = parse_database_id(database)
    if not did:
        raise NotionError("Paste the link to your Notion database in Settings, Integrations.")
    name = ""
    try:
        db = api.call("GET", f"/databases/{did}")
        name = _plain_title(db.get("title") or [])
        sources = [s for s in (db.get("data_sources") or []) if isinstance(s, dict) and s.get("id")]
        if not sources:
            raise NotionError("That Notion database has no data source Earshot can add pages to.")
        ds_id = sources[0]["id"]
    except NotionError as e:
        if e.code != "object_not_found":
            raise
        # a data source's own link/id (Notion's "Copy link to data source") works too
        try:
            ds = api.call("GET", f"/data_sources/{did}")
        except NotionError:
            raise e
        ds_id = did
        return _target_from(ds, did, ds_id, name)
    ds = api.call("GET", f"/data_sources/{ds_id}")
    return _target_from(ds, did, ds_id, name)


def _target_from(ds: dict, did: str, ds_id: str, name: str) -> Target:
    title, date, people, people_type = _pick_props(ds.get("properties") or {})
    if not title:
        raise NotionError("That Notion database has no title property.")
    name = name or _plain_title(ds.get("title") or []) or "Untitled database"
    return Target(database_id=did, data_source_id=ds_id, name=name, title_prop=title,
                  date_prop=date, people_prop=people, people_type=people_type)


def check(token: str, database: str, *, transport=None) -> Target:
    """Connect and read the database. Raises NotionError with a readable reason."""
    with _Api(token, transport=transport) as api:
        return _resolve(api, database)


def describe(t: Target) -> str:
    """One line for the Integrations page: which database and what gets filled."""
    filled = [f"title in “{t.title_prop}”"]
    if t.date_prop:
        filled.append(f"date in “{t.date_prop}”")
    if t.people_prop:
        filled.append(f"attendees in “{t.people_prop}”")
    return f"Connected to “{t.name}”: " + ", ".join(filled)


# ------------------------------------------------------------- properties ----

def _option(name: str) -> str:
    # multi-select option names can't contain commas
    return name.replace(",", " ").strip()[:_OPTION_MAX]


def build_properties(t: Target, *, title: str, date_start: str = "", date_end: str = "",
                     attendees: Optional[list] = None) -> dict:
    props: dict = {t.title_prop: {"title": rich_text(re.sub(r"\*\*(.+?)\*\*", r"\1", title or "")
                                                     or "Meeting notes")[:_RICH_MAX]}}
    if t.date_prop and date_start:
        date = {"start": date_start}
        if date_end:
            date["end"] = date_end
        props[t.date_prop] = {"date": date}
    people = [a for a in (attendees or []) if isinstance(a, str) and a.strip()]
    if t.people_prop and people:
        if t.people_type == "multi_select":
            seen, opts = set(), []
            for a in people:
                n = _option(a)
                if n and n.lower() not in seen:
                    seen.add(n.lower())
                    opts.append({"name": n})
            props[t.people_prop] = {"multi_select": opts[:100]}
        else:
            props[t.people_prop] = {"rich_text": rich_text(", ".join(people))}
    return props


# ------------------------------------------------------------------ send ----

@dataclass
class Sent:
    page_id: str
    url: str
    created: bool   # False when an existing page was updated


def _append(api: _Api, block_id: str, blocks: list[dict]) -> list[dict]:
    made: list[dict] = []
    for i in range(0, len(blocks), _MAX_CHILDREN):
        res = api.call("PATCH", f"/blocks/{block_id}/children",
                       {"children": blocks[i:i + _MAX_CHILDREN]})
        made += [b for b in (res.get("results") or []) if isinstance(b, dict)]
    return made


def _write_body(api: _Api, page_id: str, blocks: list[dict], transcript: list[dict]) -> None:
    if blocks:
        _append(api, page_id, blocks)
    if transcript:
        made = _append(api, page_id, [{"object": "block", "type": "toggle",
                                       "toggle": {"rich_text": rich_text("Transcript")}}])
        toggle_id = (made[-1] if made else {}).get("id")
        if toggle_id:
            _append(api, toggle_id, transcript)


def _usable_page(api: _Api, page_id: str, t: Target) -> bool:
    """Whether a previously sent page can be updated in place: it still exists,
    isn't in the trash, and lives in the database that's configured now."""
    try:
        page = api.call("GET", f"/pages/{page_id}")
    except NotionError as e:
        if e.code in ("object_not_found", "validation_error") or e.status in (400, 404):
            return False
        raise
    if page.get("in_trash") or page.get("archived") or page.get("is_archived"):
        return False
    parent = page.get("parent") or {}
    ds = (parent.get("data_source_id") or "").replace("-", "")
    db = (parent.get("database_id") or "").replace("-", "")
    return (ds == t.data_source_id.replace("-", "")
            or db == t.database_id.replace("-", ""))


def send_meeting(token: str, database: str, *, title: str, notes: Optional[dict],
                 agenda: str = "", meta_line: str = "", date_start: str = "",
                 date_end: str = "", attendees: Optional[list] = None,
                 transcript: str = "", page_id: Optional[str] = None,
                 transport=None, sleep: Callable[[float], None] = time.sleep) -> Sent:
    """Create the meeting's page, or rewrite `page_id` in place when it still
    exists in the configured database.

    If the page is made but writing its body fails part-way, the NotionError
    carries `page_id`, so the caller can remember the page and the next try
    rewrites it instead of making a second one."""
    with _Api(token, transport=transport, sleep=sleep) as api:
        t = _resolve(api, database)
        props = build_properties(t, title=title, date_start=date_start, date_end=date_end,
                                 attendees=attendees)
        body = build_blocks(notes, agenda=agenda, meta_line=meta_line)
        trans = transcript_paragraphs(transcript) if transcript else []

        if page_id and _usable_page(api, page_id, t):
            api.call("PATCH", f"/pages/{page_id}", {"properties": props, "erase_content": True})
            try:
                _write_body(api, page_id, body, trans)
            except NotionError as e:
                e.page_id = page_id
                raise
            return Sent(page_id=page_id, url=page_url(page_id), created=False)

        first, rest = body[:_MAX_CHILDREN], body[_MAX_CHILDREN:]
        page = api.call("POST", "/pages", {
            "parent": {"type": "data_source_id", "data_source_id": t.data_source_id},
            "properties": props,
            "children": first,
        })
        new_id = page.get("id") or ""
        if not new_id:
            raise NotionError("Notion didn't return the new page's id.")
        try:
            _write_body(api, new_id, rest, trans)
        except NotionError as e:
            e.page_id = new_id
            raise
        return Sent(page_id=new_id, url=page.get("url") or page_url(new_id), created=True)


def meta_line_for(m, *, project: str = "") -> str:
    bits = [m.date_text or ""]
    try:
        mins = int(float(m.duration_secs or 0) / 60 + 0.5)
    except (TypeError, ValueError):
        mins = 0
    if mins > 0:
        bits.append(f"{mins // 60} h {mins % 60} min" if mins >= 60 else f"{mins} min")
    if m.attendees:
        bits.append(", ".join(m.attendees))
    if project:
        bits.append(f"Project: {project}")
    return "  ·  ".join(b for b in bits if b)


def send_for_meeting(token: str, database: str, m, *, include_transcript: bool = False,
                     project: str = "", transport=None,
                     sleep: Callable[[float], None] = time.sleep) -> Sent:
    """send_meeting() for a stored Meeting."""
    cal = m.calendar_event if isinstance(getattr(m, "calendar_event", None), dict) else {}
    start = cal.get("start") or m.date_iso or ""
    end = (cal.get("end") or "") if cal.get("start") else ""
    return send_meeting(
        token, database, title=m.title or "", notes=m.notes, agenda=m.agenda or "",
        meta_line=meta_line_for(m, project=project), date_start=start, date_end=end,
        attendees=m.attendees, transcript=(m.transcript or "") if include_transcript else "",
        page_id=m.notion_page_id or None, transport=transport, sleep=sleep,
    )
