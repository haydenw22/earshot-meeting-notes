"""Push open action items into Todoist (unified API v1, single personal token).

Task-manager sync is where action items stop dying in notes: each open item
becomes a Todoist task titled with the task text, with the meeting + owner in
the description. Items remember their created task id so re-sending a meeting
never duplicates them.

Todoist shut down the REST v2 API this used to call (every /rest/v2 request
now answers 410 Gone). The two endpoints used here kept their paths and fields
under /api/v1: POST /tasks takes the same content/description/due_date body and
returns the task with a string `id`; GET /projects still answers 200 for a
valid token (its body became a paginated object, which ping() never reads).
"""
from __future__ import annotations

import httpx

_API = "https://api.todoist.com/api/v1"


class TodoistError(RuntimeError):
    pass


def ping(token: str, timeout: float = 8.0) -> bool:
    if not (token or "").strip():
        return False
    try:
        r = httpx.get(f"{_API}/projects", headers={"Authorization": f"Bearer {token}"},
                      timeout=timeout)
        return r.status_code == 200
    except httpx.HTTPError:
        return False


def create_task(token: str, content: str, description: str = "", due_date: str | None = None,
                 timeout: float = 15.0) -> str:
    """Create one task; returns its Todoist id."""
    payload = {"content": content, "description": description}
    if due_date:
        payload["due_date"] = due_date  # plain YYYY-MM-DD
    try:
        r = httpx.post(
            f"{_API}/tasks",
            headers={"Authorization": f"Bearer {token}"},
            json=payload,
            timeout=timeout,
        )
    except httpx.HTTPError as e:
        raise TodoistError(f"could not reach Todoist: {e}") from e
    if r.status_code in (401, 403):
        raise TodoistError("Todoist rejected the token — check Integrations.")
    if r.status_code == 429:
        raise TodoistError("Todoist rate-limited the request; try again in a minute.")
    if r.status_code not in (200, 204):
        raise TodoistError(f"Todoist returned {r.status_code}: {r.text[:200]}")
    try:
        return str(r.json().get("id") or "")
    except ValueError:
        return ""


def merge_sent_ids(current: dict, sent: dict) -> dict:
    """Copy the task ids send_open_items() stamped on `sent` (the notes as they
    were when the send began) onto `current` (the notes as they are now), and
    return `current`.

    A send makes one HTTP call per item, which is plenty of time to tick an
    item, keep or dismiss a suggestion, or set a due date. Writing `sent` back
    whole undid all of that. Items are matched by position and wording; one
    reworded during the send keeps its position if nothing was added or
    removed, and is otherwise left without an id rather than given a wrong one."""
    now = current.get("action_items") if isinstance(current, dict) else None
    was = sent.get("action_items") if isinstance(sent, dict) else None
    if not isinstance(now, list) or not isinstance(was, list):
        return current

    def wording(item) -> str:
        return (item.get("task") or "").strip() if isinstance(item, dict) else ""

    def free(item) -> bool:
        return isinstance(item, dict) and not item.get("todoist_id")

    for i, old in enumerate(was):
        if not (isinstance(old, dict) and old.get("todoist_id")):
            continue
        here = now[i] if i < len(now) else None
        if isinstance(here, dict) and wording(here) == wording(old):
            target = here
        else:
            target = next((x for x in now if free(x) and wording(x) == wording(old)), None)
            if target is None and len(now) == len(was):
                target = here  # reworded in place while it was sending
        if free(target):
            target["todoist_id"] = old["todoist_id"]
    return current


def send_open_items(token: str, notes: dict, *, meeting_title: str, date_text: str) -> tuple[int, int]:
    """Create a task for every OPEN action item that hasn't been sent before.
    Mutates the items in `notes` (adds todoist_id). Returns (sent, skipped)."""
    if not (token or "").strip():
        raise TodoistError("No Todoist token configured (Integrations).")
    sent = skipped = 0
    for a in notes.get("action_items") or []:
        if not isinstance(a, dict) or a.get("done"):
            continue
        if not a.get("confirmed", True):
            continue  # AI suggestions aren't real tasks until the user keeps them
        if a.get("todoist_id"):
            skipped += 1
            continue
        task = (a.get("task") or "").strip()
        if not task:
            continue
        owner = f"Owner: {a['owner']}\n" if a.get("owner") else ""
        desc = f"{owner}From meeting: {meeting_title} ({date_text}) — via Earshot"
        a["todoist_id"] = create_task(token, task, desc, due_date=a.get("due"))
        sent += 1
    return sent, skipped
