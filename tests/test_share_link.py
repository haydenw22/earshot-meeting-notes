"""Tests for v0.34.0: public share links + Keep all / Delete all triage.

Covers: the /v1/share payload builder (suggestion filtering, transcript
opt-in), the REAL httpx request encoding (per the v0.22.1 lesson: build
httpx.Request and read() it, never just stub), the share_url DB column
round-trip, the ShareDialog in cloud/self-host modes, and the bulk
keep-all/delete-all mutations on the detail page.

v0.38.2: every share request says which library the meeting id belongs to and
which link the meeting already has (publish, Stop sharing, and deleting a
shared meeting), so two computers on one account stop sharing one page.

Run:  QT_QPA_PLATFORM=offscreen python tests/test_share_link.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="earshot_test_")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from meeting_notes.config import Config  # noqa: E402
from meeting_notes.notes import share, share_link  # noqa: E402
from meeting_notes.storage import deletion  # noqa: E402
from meeting_notes.storage.repository import MeetingRepository  # noqa: E402
from meeting_notes.ui import page_detail  # noqa: E402
from meeting_notes.ui.page_detail import DetailPage  # noqa: E402
from meeting_notes.ui.share_dialog import ShareDialog  # noqa: E402
from meeting_notes.ui.theme_controller import ThemeController  # noqa: E402


def check(label, cond):
    print(("  ok  " if cond else " FAIL ") + label)
    assert cond, label


class _Shell:
    def show_home(self):
        pass

    def open_meeting(self, _mid):
        pass

    def notify_data_changed(self):
        self.notified = True


class _Box:
    """Stands in for QMessageBox so no real dialog can open. It answers
    "Create a public link?" with its Create button and declines everything
    else (so "Open in browser" is never pressed)."""
    StandardButton = QMessageBox.StandardButton
    ButtonRole = QMessageBox.ButtonRole
    shown: list = []

    def __init__(self, *_a):
        self._title, self._first = "", None

    def setWindowTitle(self, title):
        self._title = title
        _Box.shown.append(title)

    def setText(self, _text):
        pass

    def addButton(self, *_a):
        button = object()
        self._first = self._first or button
        return button

    def exec(self):
        return 0

    def clickedButton(self):
        return self._first if self._title == "Create a public link?" else None

    @staticmethod
    def _note(_parent, title, *_a, **_k):
        _Box.shown.append(title)

    critical = warning = information = question = _note


API = "https://api.tryearshot.app"
LINK = "https://tryearshot.app/u/hayden/q3-budget-review-" + "ab" * 8


def _recording_httpx(sent):
    """Replacements for httpx.post / httpx.delete that build the REAL request
    (so a bad shape still raises in httpx's encoder), keep it, and answer the
    way the server does. Nothing touches the network."""
    def sender(method):
        def send(url, **kw):
            kw.pop("timeout", None)
            req = httpx.Request(method, url, **kw)
            req.read()
            sent.append(req)
            body = {"url": LINK, "created": True} if method == "POST" else {"ok": True, "deleted": True}
            return httpx.Response(200, json=body, request=req)
        return send
    return sender("POST"), sender("DELETE")


def _settle(app, worker):
    worker.wait(10000)
    for _ in range(30):
        app.processEvents()


def _library_checks(app, repo, cfg, page, m) -> None:
    print("== share requests say which library the meeting id belongs to ==")
    check("a fresh install has no library id and Cloud sync off",
          cfg.cloud_sync_library_id == "" and cfg.cloud_sync_enabled is False)
    lib = share_link.library_id(cfg)
    check("the first share makes one", len(lib) == 36 and cfg.cloud_sync_library_id == lib)
    check("and saves it, so the next launch sends the same id",
          Config.load().cloud_sync_library_id == lib)
    check("without switching Cloud sync on", cfg.cloud_sync_enabled is False)
    saves, real_save = [], Config.save
    Config.save = lambda self: saves.append(1)
    try:
        check("asking again gives the same id and rewrites nothing",
              share_link.library_id(cfg) == lib and not saves)
    finally:
        Config.save = real_save

    sent: list = []
    real = (httpx.post, httpx.delete, page_detail.QMessageBox)
    httpx.post, httpx.delete = _recording_httpx(sent)
    page_detail.QMessageBox = _Box
    try:
        url = share_link.publish(m, base_url=API, token="tok", library_id=lib)
        body = json.loads(sent[-1].read())
        check("publish returns the server's link", url == LINK)
        check("publish sends the library id next to the meeting id",
              body["library_id"] == lib and body["meeting_id"] == m.id)
        check("a first share has no link to send", "share_url" not in body)
        repo.update(m.id, share_url=LINK)
        share_link.publish(repo.get(m.id), base_url=API, token="tok", library_id=lib)
        body = json.loads(sent[-1].read())
        check("a re-share sends the link the meeting already has",
              body["share_url"] == LINK and body["library_id"] == lib)

        other = Config()  # the same account's other computer: its own library, the same meeting id
        other_lib = share_link.library_id(other)
        share_link.publish(m, base_url=API, token="tok2", library_id=other_lib)
        body2 = json.loads(sent[-1].read())
        check("another library's meeting with the same id is told apart",
              body2["meeting_id"] == body["meeting_id"] and body2["library_id"] != body["library_id"])
        cfg.save()  # put this computer's settings file back

        share_link.unpublish(m.id, base_url=API, token="tok", library_id=lib, share_url=LINK)
        req = sent[-1]
        check("unshare is still DELETE /v1/share/<meeting id>, signed in",
              req.method == "DELETE" and req.url.path == f"/v1/share/{m.id}"
              and req.headers["authorization"] == "Bearer tok")
        check("and names the library and the link in the query",
              dict(req.url.params) == {"library_id": lib, "share_url": LINK})
        share_link.unpublish(m.id, base_url=API, token="tok")
        check("with neither, the request is the one older servers always got",
              sent[-1].url.query == b"")

        print("== deleting a shared meeting ==")
        cfg.account_mode, cfg.cloud_token = "cloud", "device-token"
        sent.clear()
        why = deletion._take_down_public_page(repo.get(m.id), cfg)
        check("taking the page down on delete names the library and the link",
              why == "" and len(sent) == 1 and sent[0].url.path == f"/v1/share/{m.id}"
              and dict(sent[0].url.params) == {"library_id": lib, "share_url": LINK})

        print("== the Share dialog's actions ==")
        repo.update(m.id, share_url=None)
        page.load(m.id)
        sent.clear()
        page._share_publish(repo.get(m.id), include_transcript=False)
        _settle(app, page._share_worker)
        body = json.loads(sent[-1].read())
        check("Create public link asks first, then sends the library id",
              "Create a public link?" in _Box.shown and sent[-1].method == "POST"
              and body["library_id"] == lib and "share_url" not in body)
        check("the new link is stored on the meeting", repo.get(m.id).share_url == LINK)
        page._share_publish(repo.get(m.id), include_transcript=False)
        _settle(app, page._share_worker)
        body = json.loads(sent[-1].read())
        check("Update public link sends the library id and the stored link",
              body["library_id"] == lib and body["share_url"] == LINK)
        page._share_unpublish(repo.get(m.id))
        _settle(app, page._unshare_worker)
        check("Stop sharing names the library and the link",
              sent[-1].method == "DELETE" and dict(sent[-1].url.params) == {"library_id": lib, "share_url": LINK})
        check("and the meeting forgets the link", repo.get(m.id).share_url is None)
    finally:
        httpx.post, httpx.delete, page_detail.QMessageBox = real


NOTES = {
    "title": "Q3 Budget Review",
    "summary": "We agreed the **$40k** cap.",
    "attendees": ["Hayden", "Jesiah"],
    "action_items": [
        {"task": "Kept open", "owner": "Sam", "confirmed": True, "done": False},
        {"task": "Done legacy (no flag)", "done": True},
        {"task": "Suggested only", "confirmed": False, "done": False},
    ],
    "sections": [{"heading": "Budget", "bullets": ["Cap **$40k**", "Review in Q4"]}],
}


def main() -> int:
    app = QApplication.instance() or QApplication([])  # noqa: F841
    cfg = Config()
    theme = ThemeController(cfg)
    shell = _Shell()
    repo = MeetingRepository()

    m = repo.create(date_text="13th July 2026", date_iso="2026-07-13", attendees=["Hayden", "Jesiah"])
    repo.update(m.id, title="Q3 Budget Review", status="Done", duration_secs=2700.0,
                transcript="Me: hello\nThem: hi", notes_json=json.dumps(NOTES))
    m = repo.get(m.id)

    print("== share payload builder ==")
    p = share.to_share_payload(m, include_transcript=False)
    check("payload carries meeting id", p["meeting_id"] == m.id)
    check("payload title from notes", p["title"] == "Q3 Budget Review")
    check("duration in minutes", p["duration_mins"] == 45)
    tasks = [a["task"] for a in p["action_items"]]
    check("kept + done items included", "Kept open" in tasks and "Done legacy (no flag)" in tasks)
    check("unvetted suggestion EXCLUDED from public payload", "Suggested only" not in tasks)
    check("sections carried", p["sections"][0]["heading"] == "Budget"
          and p["sections"][0]["bullets"][0] == "Cap **$40k**")
    check("no transcript unless asked", p["transcript"] == "")
    p2 = share.to_share_payload(m, include_transcript=True)
    check("transcript included when asked", "Them: hi" in p2["transcript"])

    print("== the REAL request encodes (v0.22.1 lesson) ==")
    req = httpx.Request("POST", "https://api.tryearshot.app/v1/share",
                        headers={"Authorization": "Bearer tok"}, json=p)
    raw = req.read()
    check("JSON body is bytes and non-empty", isinstance(raw, bytes) and len(raw) > 0)
    body = json.loads(raw)
    check("body round-trips the payload", body["title"] == "Q3 Budget Review"
          and body["meeting_id"] == m.id)
    check("content-type is application/json", req.headers["content-type"] == "application/json")
    dreq = httpx.Request("DELETE", f"https://api.tryearshot.app/v1/share/{m.id}",
                         headers={"Authorization": "Bearer tok"})
    check("unshare path carries the meeting id", dreq.url.path == f"/v1/share/{m.id}")

    print("== share_url column round-trip ==")
    check("fresh meeting has no share_url", (repo.get(m.id).share_url or "") == "")
    repo.update(m.id, share_url="https://tryearshot.app/u/hayden/q3-abcdef0123456789")
    check("share_url persists", repo.get(m.id).share_url.endswith("abcdef0123456789"))
    repo.update(m.id, share_url=None)
    check("share_url clears on unshare", repo.get(m.id).share_url is None)

    print("== ShareDialog ==")
    dlg = ShareDialog(None, theme, title="Q3", has_transcript=True, cloud=True, share_url="")
    check("cloud mode enables the link button", dlg.link_btn.isEnabled())
    check("link button says Create", dlg.link_btn.text() == "Create public link")
    check("transcript unchecked by default", dlg.include_transcript is False)
    dlg.tr_check.setChecked(True)
    check("transcript opt-in works", dlg.include_transcript is True)
    dlg2 = ShareDialog(None, theme, title="Q3", has_transcript=False, cloud=False, share_url="")
    check("self-host mode disables the link button", not dlg2.link_btn.isEnabled())
    check("no-transcript disables the checkbox", not dlg2.tr_check.isEnabled())
    url = "https://tryearshot.app/u/hayden/q3-abcdef0123456789"
    dlg3 = ShareDialog(None, theme, title="Q3", has_transcript=True, cloud=True, share_url=url)
    check("existing link shows Update label", dlg3.link_btn.text() == "Update public link")
    check("existing link shown read-only", dlg3.url_box.text() == url and dlg3.url_box.isReadOnly())
    dlg3._copy(url)
    check("Copy link puts the URL on the clipboard", QApplication.clipboard().text() == url)

    print("== Keep all / Delete all ==")
    page = DetailPage(shell, repo, cfg, theme)
    page.load(m.id)
    page._keep_all_actions()
    kept = repo.get(m.id).notes["action_items"]
    check("keep all confirms every item", all(a.get("confirmed") for a in kept))
    check("keep all deletes nothing", len(kept) == 3)

    repo.update(m.id, notes_json=json.dumps(NOTES))  # reset to mixed state
    page.load(m.id)
    page._delete_all_suggestions()
    left = repo.get(m.id).notes["action_items"]
    check("delete all removes only unvetted suggestions", [a["task"] for a in left]
          == ["Kept open", "Done legacy (no flag)"])
    check("shell notified of the change", getattr(shell, "notified", False))

    _library_checks(app, repo, cfg, page, repo.get(m.id))

    print("\nall good")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
