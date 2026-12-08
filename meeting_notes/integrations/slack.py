"""Post a meeting's notes to a Slack channel through an Incoming Webhook.

The user makes the webhook in Slack (an app with Incoming Webhooks turned on,
added to the channel) and pastes its URL into Integrations. Each webhook posts
to one channel, so there's no OAuth app, no token and nothing on a server: the
notes go straight from this computer to Slack.

The message is Block Kit: a header with the meeting's title, a context line
(date, length, attendees, project), the summary, action items and one section
per topic. Slack caps a message at 50 blocks and a section's text at 3000
characters, so long notes are split across sections and, past a sensible
length, trimmed with a note saying so. Notes use **bold** (Markdown); Slack's
mrkdwn bold is *single* asterisks, and &, < and > must be escaped.
"""
from __future__ import annotations

import re
import time
from typing import Callable, Optional
from urllib.parse import urlparse

import httpx

from ..util.dues import due_date_text

# Slack's documented webhook hosts (commercial and GovSlack).
_HOSTS = ("hooks.slack.com", "hooks.slack-gov.com")

_MAX_BLOCKS = 50          # Block Kit: blocks per message
_HEADER_MAX = 150         # header block: plain_text characters
_SECTION_MAX = 3000       # section block: text characters
_CONTEXT_MAX = 2000       # one context text element (kept well under any limit)
_BODY_BUDGET = 12_000     # total body text before trimming: readable, and far below Slack's ceilings
_FALLBACK_MAX = 2000      # the top-level `text` used in notifications

TRIMMED_NOTE = "Notes trimmed to fit in Slack. The full notes are in Earshot."


class SlackError(RuntimeError):
    pass


def check_url(url: str) -> str:
    """Return the cleaned webhook URL, or raise SlackError if it isn't one.

    Only Slack's own webhook hosts over HTTPS are accepted: the URL is where
    meeting notes get sent, so a typo or a pasted page link must not send them
    anywhere else."""
    url = (url or "").strip()
    if not url:
        raise SlackError("No Slack webhook link is set. Add one in Settings, Integrations.")
    try:
        u = urlparse(url)
    except ValueError:
        u = None
    if u is None or u.scheme != "https" or (u.hostname or "").lower() not in _HOSTS \
            or len((u.path or "").strip("/")) < 3:
        raise SlackError(
            "That doesn't look like a Slack webhook link. It should start with "
            "https://hooks.slack.com/")
    return url


# ------------------------------------------------------------------ text ----

def _escape(text: str) -> str:
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def mrkdwn(text: str) -> str:
    """Notes text (with **bold**) to Slack mrkdwn: escaped, single-asterisk bold."""
    return re.sub(r"\*\*(.+?)\*\*", r"*\1*", _escape(text))


def _plain(text: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"\1", text or "")


def _clip(text: str, limit: int) -> str:
    text = text or ""
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _duration(secs) -> str:
    try:
        mins = int(float(secs) / 60 + 0.5)  # half a minute rounds up (round() goes to even)
    except (TypeError, ValueError):
        return ""
    if mins <= 0:
        return ""
    return f"{mins // 60} h {mins % 60} min" if mins >= 60 else f"{mins} min"


def _split(text: str, limit: int) -> list[str]:
    """Split text into pieces of at most `limit`, on line breaks where possible."""
    out, cur = [], ""
    for line in text.split("\n"):
        while len(line) > limit:  # one enormous line: hard cut
            if cur:
                out.append(cur)
                cur = ""
            out.append(line[:limit])
            line = line[limit:]
        candidate = f"{cur}\n{line}" if cur else line
        if len(candidate) > limit:
            out.append(cur)
            cur = line
        else:
            cur = candidate
    if cur:
        out.append(cur)
    return [p for p in out if p.strip()]


def _action_line(a: dict) -> str:
    box = "☑" if a.get("done") else "☐"
    line = f"{box} {mrkdwn(a.get('task') or '')}"
    if a.get("owner"):
        line += f" · *{_escape(a['owner'])}*"
    due = due_date_text(a.get("due"))
    if due:
        line += f" · due {_escape(due)}"
    if not a.get("confirmed", True) and not a.get("done"):
        line += " _(suggested)_"
    return line


def build_message(*, title: str, notes: Optional[dict], date_text: str = "",
                  attendees: Optional[list] = None, duration_secs=None,
                  project: str = "", share_url: str = "") -> dict:
    """The webhook payload (Block Kit + plain-text fallback) for one meeting."""
    notes = notes if isinstance(notes, dict) else {}
    title = _plain(title or notes.get("title") or "Meeting notes").strip() or "Meeting notes"
    people = [p for p in (attendees or notes.get("attendees") or []) if isinstance(p, str) and p.strip()]

    blocks: list[dict] = [{
        "type": "header",
        "text": {"type": "plain_text", "text": _clip(title, _HEADER_MAX), "emoji": True},
    }]
    meta = [b for b in (date_text, _duration(duration_secs)) if b]
    if people:
        meta.append(", ".join(people))
    if project:
        meta.append(f"Project: {project}")
    if meta:
        blocks.append({"type": "context", "elements": [
            {"type": "mrkdwn", "text": _clip(_escape("  ·  ".join(meta)), _CONTEXT_MAX)}]})

    # Body: each entry is one logical part, split into ≤3000-character sections.
    parts: list[str] = []
    if (notes.get("summary") or "").strip():
        parts.append(mrkdwn(notes["summary"].strip()))
    items = [a for a in (notes.get("action_items") or []) if isinstance(a, dict) and (a.get("task") or "").strip()]
    if items:
        parts.append("*Action items*\n" + "\n".join(_action_line(a) for a in items))
    for sec in notes.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        bullets = [b for b in (sec.get("bullets") or []) if isinstance(b, str) and b.strip()]
        heading = (sec.get("heading") or "").strip()
        if not bullets and not heading:
            continue
        lines = [f"*{_escape(heading)}*"] if heading else []
        lines += [f"• {mrkdwn(b.strip())}" for b in bullets]
        parts.append("\n".join(lines))

    # Room for the closing context block (and a trimmed note) under the cap.
    room = _MAX_BLOCKS - len(blocks) - 2
    used = 0
    trimmed = False
    for part in parts:
        for piece in _split(part, _SECTION_MAX):
            if room <= 0 or used + len(piece) > _BODY_BUDGET:
                trimmed = True
                break
            blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": piece}})
            room -= 1
            used += len(piece)
        if trimmed:
            break
    if not parts:
        blocks.append({"type": "section", "text": {
            "type": "mrkdwn", "text": "_No notes yet for this meeting._"}})

    footer = "Sent from Earshot"
    if trimmed:
        footer = f"{TRIMMED_NOTE}  ·  {footer}"
    if share_url and share_url.startswith("https://"):
        footer += f"  ·  <{share_url}|Open the full notes>"
    blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": footer}]})

    summary = _plain(notes.get("summary") or "").strip()
    fallback = f"{title}: {summary}" if summary else title
    return {"text": _clip(fallback, _FALLBACK_MAX), "blocks": blocks}


def message_for_meeting(m, *, project: str = "") -> dict:
    return build_message(
        title=m.title or "", notes=m.notes, date_text=m.date_text or "",
        attendees=m.attendees, duration_secs=m.duration_secs, project=project,
        share_url=getattr(m, "share_url", "") or "",
    )


# ------------------------------------------------------------------ send ----

_ERRORS = {
    "no_service": "Slack doesn't recognise this webhook link any more (it was probably "
                  "removed). Make a new one in Slack and paste it in Integrations.",
    "no_service_id": "Slack doesn't recognise this webhook link. Copy it again from Slack.",
    "no_team": "Slack doesn't recognise this webhook link. Copy it again from Slack.",
    "invalid_token": "Slack rejected this webhook link. Make a new one in Slack and paste it "
                     "in Integrations.",
    "no_active_hooks": "This webhook has been turned off in Slack.",
    "team_disabled": "This Slack workspace has been disabled.",
    "channel_not_found": "The Slack channel this webhook posts to no longer exists.",
    "channel_is_archived": "The Slack channel this webhook posts to is archived.",
    "action_prohibited": "Your Slack admin's settings don't allow this webhook to post.",
    "posting_to_general_channel_denied": "Only Slack admins can post to that channel.",
    "invalid_payload": "Slack couldn't read the message Earshot sent (invalid_payload).",
    "too_many_attachments": "Slack refused the message as too large.",
    "user_not_found": "Slack couldn't find the person this webhook posts to.",
}


def _friendly(status: int, body: str) -> str:
    key = (body or "").strip().split()[0] if (body or "").strip() else ""
    if key in _ERRORS:
        return _ERRORS[key]
    if status == 404:
        return _ERRORS["no_service"]
    if status in (401, 403):
        return _ERRORS["invalid_token"]
    if status == 410:
        return _ERRORS["channel_is_archived"]
    if status == 429:
        return "Slack is limiting how fast messages can be posted. Try again in a minute."
    return f"Slack returned {status}: {(body or '').strip()[:200]}"


def post(url: str, payload: dict, *, transport: Optional[httpx.BaseTransport] = None,
         timeout: float = 15.0, sleep: Callable[[float], None] = time.sleep) -> None:
    """POST `payload` to the webhook. Raises SlackError with a readable reason."""
    url = check_url(url)
    with httpx.Client(transport=transport, timeout=timeout) as client:
        for attempt in range(3):
            try:
                r = client.post(url, json=payload)
            except httpx.HTTPError as e:
                raise SlackError(f"Couldn't reach Slack: {e}") from e
            if r.status_code == 429 and attempt < 2:
                try:
                    wait = float(r.headers.get("Retry-After") or 1)
                except ValueError:
                    wait = 1.0
                sleep(max(0.5, min(wait, 30.0)))
                continue
            break
    if r.status_code == 200:
        return
    raise SlackError(_friendly(r.status_code, r.text))


def send_test(url: str, *, transport: Optional[httpx.BaseTransport] = None) -> None:
    post(url, {"text": "Earshot is connected. Meeting notes will be posted to this channel."},
         transport=transport)


def post_meeting(url: str, m, *, project: str = "",
                 transport: Optional[httpx.BaseTransport] = None) -> None:
    post(url, message_for_meeting(m, project=project), transport=transport)
