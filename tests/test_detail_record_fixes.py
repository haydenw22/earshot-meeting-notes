"""Regression tests for the v0.38.1 fixes on the meeting page, the record page
and the always-on-top windows. Each section failed against v0.38.0.

  - the recording overlay and the call prompt stay visible on a Mac while
    another app is in front (they were hidden exactly when a call was on)
  - Re-transcribe works for an imported file
  - sending to Todoist doesn't undo edits made while it was sending
  - what went wrong with a meeting is shown on its page
  - Delete / Stop sharing act on the meeting they were opened for, even if the
    page moves to another meeting while the question is on screen
  - reopening the record page keeps the chosen template, project and mic
  - Stop saves the audio into the folder it was recorded into
  - deleting a shared meeting takes its public page down

Run:  QT_QPA_PLATFORM=cocoa python tests/test_detail_record_fixes.py   (macOS)
      QT_QPA_PLATFORM=offscreen python tests/test_detail_record_fixes.py
      ... test_detail_record_fixes.py overlay todoist    (only those sections)
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import types
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="earshot_test_")
os.environ.pop("ANTHROPIC_API_KEY", None)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox  # noqa: E402

from meeting_notes import paths  # noqa: E402
from meeting_notes.audio import writer  # noqa: E402
from meeting_notes.audio.devices import AudioDevice  # noqa: E402
from meeting_notes.config import Config  # noqa: E402
from meeting_notes.integrations import todoist  # noqa: E402
from meeting_notes.notes import share_link  # noqa: E402
from meeting_notes.pipeline import processing  # noqa: E402
from meeting_notes.storage import db as dbmod  # noqa: E402
from meeting_notes.storage.repository import MeetingRepository  # noqa: E402
from meeting_notes.transcription.earshot_client import CloudError  # noqa: E402
from meeting_notes.ui import page_detail, page_record  # noqa: E402
from meeting_notes.ui.call_watcher import CallToast  # noqa: E402
from meeting_notes.ui.overlay import RecordingOverlay  # noqa: E402
from meeting_notes.ui.theme_controller import ThemeController  # noqa: E402

YES, NO = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No


def check(label, cond):
    print(("  ok  " if cond else " FAIL ") + label)
    assert cond, label


class _Boxes:
    """Stands in for QMessageBox: records what was asked and answers from a
    queue (default Yes), optionally running a hook while the box is 'open'."""
    StandardButton = QMessageBox.StandardButton
    ButtonRole = QMessageBox.ButtonRole

    def __init__(self):
        self.shown = []
        self.answers = []
        self.while_open = None

    def question(self, _parent, title, text, *_a, **_k):
        self.shown.append((title, text))
        if self.while_open:
            hook, self.while_open = self.while_open, None
            hook()
        return self.answers.pop(0) if self.answers else YES

    def _note(self, _parent, title, text, *_a, **_k):
        self.shown.append((title, text))

    warning = critical = information = _note


def new_repo() -> MeetingRepository:
    return MeetingRepository(dbmod.connect(Path(tempfile.mkdtemp()) / "t.db"))


def wait_for(app, cond, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    app.processEvents()
    return cond()


def settle(app, worker=None):
    if worker is not None:
        worker.wait(10000)
    for _ in range(30):
        app.processEvents()


def make_detail(repo, cfg):
    shell = types.SimpleNamespace(homes=0, opened=[], cfg=cfg)
    shell.show_home = lambda: setattr(shell, "homes", shell.homes + 1)
    shell.notify_data_changed = lambda: None
    shell.open_meeting = lambda mid: shell.opened.append(mid)
    return page_detail.DetailPage(shell, repo, cfg, ThemeController(cfg)), shell


def visible_text(page) -> str:
    return "\n".join(lbl.text() for lbl in page.findChildren(QLabel))


def notes_of(*tasks) -> dict:
    return {"title": "M", "summary": "s", "attendees": [], "sections": [],
            "action_items": [{"task": t, "owner": None, "done": False, "confirmed": True, "due": None}
                             for t in tasks]}


# ---------------------------------------------------------------------------
def test_overlay(app) -> None:
    print("== overlay + call prompt: still on screen while another app is in front (macOS) ==")
    # macOS hides a Qt.Tool window whenever its app stops being the active one
    # (NSWindow.hidesOnDeactivate) unless WA_MacAlwaysShowToolWindow is set. So
    # the recording overlay vanished the moment you clicked into Zoom, and the
    # "Record it with Earshot?" prompt was never seen: it then timed out and
    # snoozed itself for the rest of the call.
    overlay = RecordingOverlay(Config())
    check("recording overlay stays visible",
          overlay.testAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow))
    toast = CallToast("Zoom is on a call.", accept_text="Record now", on_accept=lambda: None)
    check("call prompt stays visible",
          toast.testAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow))
    toast.close()
    overlay.close()


def test_import(app) -> None:
    print("== Re-transcribe on an imported file ==")
    # An import keeps its one source file (import.mp3) where a recording keeps
    # raw_me.wav / raw_them.wav. Re-transcribe only knew about recordings, so it
    # failed at once with "recording audio not found" and turned the meeting
    # red, including for the interrupted import whose own message says
    # "Open it and Re-transcribe to resume".
    repo, cfg = new_repo(), Config()
    cfg.notes_provider, cfg.anthropic_api_key = "anthropic", ""  # no AI: transcript only
    m = repo.create(date_text="d", date_iso="2026-12-07", attendees=[])
    mdir = Path(paths.meeting_dir(m.id))
    (mdir / "import.mp3").write_bytes(b"ID3 not really audio")
    repo.update(m.id, title="Imported", audio_dir=str(mdir), status="Error",
                error="Interrupted. Earshot closed before this finished.")
    seen = []

    def fake_transcribe(path, _cfg, **_kw):
        seen.append(Path(path).name)
        return {"text": "hello there", "segments": [{"start": 61.0, "end": 63.0, "text": "hello there"}]}

    boxes = _Boxes()
    saved = (page_detail.QMessageBox, processing.transcription_service.transcribe)
    page_detail.QMessageBox = boxes
    processing.transcription_service.transcribe = fake_transcribe
    try:
        page, _shell = make_detail(repo, cfg)
        page.load(m.id)
        check("Re-transcribe is offered for the import", page.act_reprocess.isEnabled())
        page._reprocess()
        settle(app, page.worker)
        after = repo.get(m.id)
        check("the imported file itself is transcribed again", seen == ["import.mp3"])
        check("the meeting gets its transcript", "[01:01] hello there" in (after.transcript or ""))
        check("and is no longer in error", after.status == "Transcribed" and not after.error)
        check("no error box", boxes.shown == [])
    finally:
        page_detail.QMessageBox, processing.transcription_service.transcribe = saved
        repo.close()


def test_todoist(app) -> None:
    print("== To Todoist: edits made while it sends are kept ==")
    # The send loaded the notes, made one HTTP call per item, then wrote that
    # same copy back. Anything ticked, kept, dismissed or re-dated meanwhile
    # was silently undone.
    repo, cfg = new_repo(), Config()
    cfg.todoist_token = "tok"
    m = repo.create(date_text="d", date_iso="2026-12-07", attendees=[])
    repo.update(m.id, title="M", status="Done",
                notes_json=json.dumps(notes_of("Send the deck", "Book the room", "Chase invoices")))
    made = []

    def fake_create(_tok, content, description="", due_date=None, timeout=15.0):
        made.append(content)
        if len(made) == 1:  # the user ticks "Book the room" while the first task is being created
            notes = repo.get(m.id).notes
            notes["action_items"][1]["done"] = True
            notes["action_items"][2]["due"] = "2026-12-24"
            repo.update(m.id, notes_json=json.dumps(notes))
        return f"task-{len(made)}"

    real_create = todoist.create_task
    todoist.create_task = fake_create
    try:
        page, _shell = make_detail(repo, cfg)
        page.load(m.id)
        page._send_todoist()
        settle(app, page._todoist_worker)
        items = repo.get(m.id).notes["action_items"]
        check("the tick made during the send survives", items[1]["done"] is True)
        check("the due date set during the send survives", items[2]["due"] == "2026-12-24")
        check("every task that was created is remembered",
              [i.get("todoist_id") for i in items] == ["task-1", "task-2", "task-3"])
        made.clear()
        page._send_todoist()
        settle(app, page._todoist_worker)
        check("so sending again creates nothing twice", made == [])
    finally:
        todoist.create_task = real_create
        repo.close()


def test_error_shown(app) -> None:
    print("== what went wrong is shown on the meeting ==")
    # The reason was saved on the meeting in nine places and read in none: a
    # failed meeting showed a red "Error" chip and nothing else, and a meeting
    # whose notes failed told everyone, Plus subscribers included, to "add an
    # Anthropic API key".
    repo = new_repo()
    cfg = Config()
    cfg.account_mode, cfg.cloud_token = "cloud", "device-token"  # an Earshot Plus user
    page, _shell = make_detail(repo, cfg)

    failed = repo.create(date_text="d", date_iso="2026-12-07", attendees=[])
    repo.update(failed.id, status="Error", error="Whisper returned 500: model not loaded")
    page.load(failed.id)
    settle(app)
    check("a failed meeting says why", "Whisper returned 500: model not loaded" in visible_text(page))

    no_notes = repo.create(date_text="d", date_iso="2026-12-07", attendees=[])
    repo.update(no_notes.id, status="Transcribed", transcript="[00:01] Me: hi",
                error="Notes failed: Earshot Plus took too long to respond. Please try again.")
    page.load(no_notes.id)
    settle(app)
    text = visible_text(page)
    check("failed notes say why", "Earshot Plus took too long to respond" in text)
    check("a Plus user isn't told to add an Anthropic key", "Anthropic" not in text)
    check("and is pointed at Re-summarise", "Re-summarise" in text)

    fine = repo.create(date_text="d", date_iso="2026-12-07", attendees=[])
    repo.update(fine.id, status="Done", transcript="[00:01] Me: hi", notes_json=json.dumps(notes_of()))
    page.load(fine.id)
    settle(app)
    check("a healthy meeting shows no error", "failed" not in visible_text(page).lower())

    cfg2 = Config()  # self-hosted, nothing configured
    cfg2.notes_provider, cfg2.anthropic_api_key = "anthropic", ""
    page2, _ = make_detail(repo, cfg2)
    plain = repo.create(date_text="d", date_iso="2026-12-07", attendees=[])
    repo.update(plain.id, status="Transcribed", transcript="[00:01] Me: hi")
    page2.load(plain.id)
    settle(app)
    check("with no AI set up, the hint names the missing setting",
          "Add your Anthropic details" in visible_text(page2))
    repo.close()


def test_dialogs(app) -> None:
    print("== a question asked about one meeting is answered for that meeting ==")
    # When a recording finishes processing, Earshot opens it. If that happened
    # while "Delete this meeting?" was on screen for an older meeting, Yes
    # deleted the NEW one (audio included): the id was read after the answer.
    repo, cfg = new_repo(), Config()
    old = repo.create(date_text="d", date_iso="2026-12-01", attendees=[])
    new = repo.create(date_text="d", date_iso="2026-12-07", attendees=[])
    for mm in (old, new):
        repo.update(mm.id, title=f"M{mm.id}", status="Done", notes_json=json.dumps(notes_of("x")))
    repo.update(old.id, share_url="https://tryearshot.app/s/old")
    repo.update(new.id, share_url="https://tryearshot.app/s/new")
    boxes = _Boxes()
    from meeting_notes.ui import delete_flow
    saved = (page_detail.QMessageBox, delete_flow.QMessageBox, share_link.unpublish)
    page_detail.QMessageBox = delete_flow.QMessageBox = boxes
    taken_down = []
    share_link.unpublish = lambda mid, **_kw: taken_down.append(mid)
    try:
        page, shell = make_detail(repo, cfg)

        page.load(old.id)
        page.load(new.id)  # the just-finished meeting opens while Share is on screen
        page._share_unpublish(repo.get(old.id))
        settle(app, page._unshare_worker)
        check("Stop sharing clears the link of the meeting it was asked about",
              repo.get(old.id).share_url is None)
        check("and leaves the other meeting's link alone",
              repo.get(new.id).share_url == "https://tryearshot.app/s/new")

        page.load(old.id)
        boxes.while_open = lambda: page.load(new.id)
        page._delete()
        ids = {mm.id for mm in repo.list()}
        check("Delete removes the meeting the question was about", old.id not in ids)
        check("the meeting that opened meanwhile is untouched", new.id in ids)
        check("the page stays on the meeting it moved to",
              page.meeting_id == new.id and shell.homes == 0)
    finally:
        page_detail.QMessageBox, delete_flow.QMessageBox, share_link.unpublish = saved
        repo.close()


class _Recorder:
    made: list = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.spool_dir = kwargs.get("spool_dir")
        self.running = False
        self.started_at = time.monotonic()
        self.mic_level = self.them_level = 0.0
        self.write_error = None
        self.capture_warning = None
        _Recorder.made.append(self)

    @property
    def elapsed(self):
        return 1.0

    def start(self):
        self.running = True

    def stop(self):
        self.running = False
        return types.SimpleNamespace(duration_secs=42.0)


def _record_page(repo, cfg):
    shell = types.SimpleNamespace(opened=[])
    shell.set_recording = lambda _a: None
    shell.notify_data_changed = lambda: None
    shell.open_meeting = lambda mid: shell.opened.append(mid)
    theme = ThemeController(cfg)
    theme.apply()
    page = page_record.RecordPage(shell, repo, cfg, theme)
    page.capture_screen.setChecked(False)
    return page, shell


def test_record_form(app) -> None:
    print("== reopening the record page keeps what you chose ==")
    # Every time the page was shown again (coming back from another page, or
    # "Record now" on the call prompt) it rebuilt its pickers from scratch:
    # the template went back to General, the project to Uncategorized and the
    # mic to the last-used one, and the meeting was recorded that way.
    repo, cfg = new_repo(), Config()
    cfg.overlay_enabled = cfg.capture_screen = False
    cfg.templates = [{"name": "Sales call", "instructions": "Focus on objections."}]
    cfg.mic_device_name = "MacBook Pro Microphone"
    client = repo.create_folder("Acme", "#22C55E")
    mics = [AudioDevice(0, "MacBook Pro Microphone", 1, 48000, False, True),
            AudioDevice(1, "USB Headset", 1, 48000, False)]
    them = AudioDevice(-1, "System audio", 2, 48000, True, True)
    saved = (page_record.dev.list_input_devices, page_record.dev.list_loopback_devices)
    page_record.dev.list_input_devices = lambda: list(mics)
    page_record.dev.list_loopback_devices = lambda: [them]
    try:
        page, _shell = _record_page(repo, cfg)
        page.on_shown()
        page.template_combo.setCurrentIndex(page.template_combo.findData("Sales call"))
        page.folder_combo.setCurrentIndex(page.folder_combo.findData(client.id))
        page.mic_combo.setCurrentIndex(1)
        page.mic_combo.activated.emit(1)  # picked by hand
        page.on_shown()  # look at another page and come back / "Record now"
        check("template kept", page.template_combo.currentData() == "Sales call")
        check("project kept", page.folder_combo.currentData() == client.id)
        check("microphone kept", page.mic_combo.currentData().name == "USB Headset")

        mics.pop()  # the headset is unplugged
        page.on_shown()
        check("a mic that has gone falls back to the saved one",
              page.mic_combo.currentData().name == "MacBook Pro Microphone")
        mics.append(AudioDevice(1, "USB Headset", 1, 48000, False))
        page.on_shown()
        check("and comes back when it is plugged in again",
              page.mic_combo.currentData().name == "USB Headset")
        repo.delete_folder(client.id)
        page.on_shown()
        check("a project that was deleted falls back to Uncategorized",
              page.folder_combo.currentData() is None)
    finally:
        page_record.dev.list_input_devices, page_record.dev.list_loopback_devices = saved
        repo.close()


def test_stop_folder(app) -> None:
    print("== Stop saves into the folder it recorded into ==")
    # Stop looked the meeting folder up again instead of using the one the
    # audio was being written to. If the recordings drive had dropped out (the
    # lookup then falls back to the default folder) or the folder was changed
    # in Settings mid-meeting, it "saved" an empty recording somewhere else and
    # pointed the meeting there, leaving the real audio where nothing looks.
    repo, cfg = new_repo(), Config()
    cfg.overlay_enabled = cfg.capture_screen = False
    cfg.auto_transcribe = False
    mics = [AudioDevice(0, "Mic", 1, 48000, False, True)]
    them = AudioDevice(-1, "System audio", 2, 48000, True, True)
    saved_to = []
    saved = (page_record.dev.list_input_devices, page_record.dev.list_loopback_devices,
             page_record.DualStreamRecorder, page_record.ensure_capture_permissions,
             page_record.QMessageBox, writer.finalize_recording)
    page_record.dev.list_input_devices = lambda: list(mics)
    page_record.dev.list_loopback_devices = lambda: [them]
    page_record.DualStreamRecorder = _Recorder
    page_record.ensure_capture_permissions = lambda *_a: None
    page_record.QMessageBox = _Boxes()
    writer.finalize_recording = lambda spool, audio_dir: saved_to.append(Path(audio_dir))
    try:
        page, _shell = _record_page(repo, cfg)
        page.on_shown()
        page.attendees.setText("Alice")  # keeps the page from navigating away afterwards
        page._start()
        mid = page.meeting_id
        recorded_into = Path(_Recorder.made[-1].spool_dir)
        paths.set_recordings_dir(tempfile.mkdtemp(prefix="earshot_elsewhere_"))
        page._toggle()  # stop
        check("the save finishes", wait_for(app, lambda: not page._saving))
        check("the audio is finalised where it was recorded", saved_to == [recorded_into])
        check("and the meeting points at that folder", repo.get(mid).audio_dir == str(recorded_into))
    finally:
        paths.set_recordings_dir(None)
        (page_record.dev.list_input_devices, page_record.dev.list_loopback_devices,
         page_record.DualStreamRecorder, page_record.ensure_capture_permissions,
         page_record.QMessageBox, writer.finalize_recording) = saved
        repo.close()


def test_delete_shared(app) -> None:
    print("== deleting a shared meeting takes its public page down ==")
    # Delete removed the meeting and its audio but left the public page online.
    # "Stop sharing" lived on the meeting that was now gone, so nothing in
    # Earshot could ever remove that page again.
    repo, cfg = new_repo(), Config()
    cfg.account_mode, cfg.cloud_token = "cloud", "device-token"
    boxes = _Boxes()
    from meeting_notes.ui import delete_flow
    saved = (delete_flow.QMessageBox, share_link.unpublish)
    delete_flow.QMessageBox = boxes
    calls = []

    def ok_unpublish(meeting_id, *, base_url, token, **_kw):
        calls.append((meeting_id, base_url, token))

    def offline_unpublish(meeting_id, **_kw):
        calls.append((meeting_id, "offline"))
        raise CloudError("Couldn't reach Earshot Plus. Check your internet connection and try again.")

    def shared(title):
        mm = repo.create(date_text="d", date_iso="2026-12-07", attendees=[])
        repo.update(mm.id, title=title, status="Done", notes_json=json.dumps(notes_of("x")),
                    share_url=f"https://tryearshot.app/s/{title}")
        return mm

    try:
        page, shell = make_detail(repo, cfg)

        a = shared("a")
        share_link.unpublish = ok_unpublish
        page.load(a.id)
        page._delete()
        check("the public page is taken down first", calls == [(a.id, cfg.cloud_api_base, "device-token")])
        check("then the meeting is deleted", a.id not in {mm.id for mm in repo.list()} and shell.homes == 1)
        check("the question says the link will stop working",
              "public link" in boxes.shown[0][1])

        b = shared("b")
        share_link.unpublish = offline_unpublish
        boxes.shown.clear()
        boxes.answers = [YES, NO]  # yes delete; no, not while the page is still online
        page.load(b.id)
        page._delete()
        kept = repo.get(b.id)
        check("if the page can't be taken down, the meeting is kept",
              kept.share_url == "https://tryearshot.app/s/b")
        check("and Earshot says why", "internet connection" in boxes.shown[-1][1])

        boxes.answers = [YES, YES]  # delete anyway
        page._delete()
        check("it can still be deleted on request", b.id not in {mm.id for mm in repo.list()})

        c = repo.create(date_text="d", date_iso="2026-12-07", attendees=[])
        calls.clear()
        boxes.answers = []
        page.load(c.id)
        page._delete()
        check("an unshared meeting deletes with no network call",
              calls == [] and c.id not in {mm.id for mm in repo.list()})
    finally:
        delete_flow.QMessageBox, share_link.unpublish = saved
        repo.close()


def test_sidebar(app) -> None:
    print("== expanding the sidebar (or moving it) keeps the page on screen ==")
    # Re-arranging the window hides its three panes first so none can flash as
    # a stray window, then puts them back. The sidebar and the icon rail were
    # shown again; the page area never was. So "Show sidebar", or moving the
    # sidebar to the other side, left an empty window until Earshot restarted.
    # (The older sidebar test never showed the window, which skips that path.)
    from meeting_notes.ui.shell import Shell

    from meeting_notes.ui import shell as shell_mod

    cfg = Config()
    theme = ThemeController(cfg)
    theme.apply()
    repo = new_repo()
    shell = Shell(repo, cfg, theme)
    real_box = shell_mod.QMessageBox
    shell_mod.QMessageBox = _Boxes()  # the close guard must never open for real in a test
    try:
        shell.show()
        settle(app)
        check("the page area is visible to start with", shell.stack.isVisible())
        shell.toggle_sidebar()  # collapse to the icon rail
        settle(app)
        check("still visible with the sidebar collapsed", shell.stack.isVisible())
        shell.toggle_sidebar()  # "Show sidebar"
        settle(app)
        check("still visible after showing the sidebar again", shell.stack.isVisible())
        check("and the sidebar itself is back", shell.sidebar.isVisible() and not shell.rail.isVisible())
        shell.set_sidebar_side("right")
        settle(app)
        check("still visible after moving the sidebar to the right", shell.stack.isVisible())
        shell.set_sidebar_side("left")
        settle(app)
        check("and after moving it back", shell.stack.isVisible())
    finally:
        shell.close()
        settle(app)
        shell_mod.QMessageBox = real_box
        repo.close()


SECTIONS = {
    "sidebar": test_sidebar,
    "overlay": test_overlay,
    "import": test_import,
    "todoist": test_todoist,
    "error": test_error_shown,
    "dialogs": test_dialogs,
    "record_form": test_record_form,
    "stop_folder": test_stop_folder,
    "delete_shared": test_delete_shared,
}


def main() -> int:
    app = QApplication.instance() or QApplication([])
    wanted = sys.argv[1:] or list(SECTIONS)
    for name in wanted:
        SECTIONS[name](app)
    print("\nDETAIL + RECORD FIX TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
