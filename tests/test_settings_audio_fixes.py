"""Regression tests for the v0.38.1 fixes in Settings, Home, the audio writer,
the Windows device list and the updater. Each section failed against v0.38.0.

  - "&" in a project name or meeting title is shown, not swallowed
  - the to-do card counts (and acts on) every open item, not the first 40
  - a template or AI action typed into Settings is saved by either Save button
  - saving Settings doesn't wipe or revert the saved microphone
  - a library of more than 500 meetings lists all of them
  - Earshot Plus users can set the language, templates and AI actions
  - recordings past the 4 GB WAV limit (about 6 hours) can still be saved
  - Windows marks the real default microphone
  - Windows won't start the installer over a live recording
  - quitting during a stalled update check doesn't abort the app

Run:  QT_QPA_PLATFORM=cocoa python tests/test_settings_audio_fixes.py   (macOS)
      QT_QPA_PLATFORM=offscreen python tests/test_settings_audio_fixes.py
      ... test_settings_audio_fixes.py rf64 templates    (only those sections)
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import types
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="earshot_test_")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu, QPushButton  # noqa: E402

from meeting_notes.audio import writer  # noqa: E402
from meeting_notes.audio.devices import AudioDevice  # noqa: E402
from meeting_notes.config import Config  # noqa: E402
from meeting_notes.storage import db as dbmod  # noqa: E402
from meeting_notes.storage.repository import MeetingRepository  # noqa: E402
from meeting_notes.ui import page_settings  # noqa: E402
from meeting_notes.ui.named_list import NamedListManager  # noqa: E402
from meeting_notes.ui.page_home import HomePage, MeetingRow  # noqa: E402
from meeting_notes.ui.theme_controller import ThemeController  # noqa: E402


def check(label, cond):
    print(("  ok  " if cond else " FAIL ") + label)
    assert cond, label


def new_repo() -> MeetingRepository:
    return MeetingRepository(dbmod.connect(Path(tempfile.mkdtemp()) / "t.db"))


def settle(app, n=30):
    for _ in range(n):
        app.processEvents()


class _Shell:
    def __init__(self, cfg=None):
        self.cfg = cfg

    def show_home(self): pass
    def show_record(self): pass
    def show_ask(self): pass
    def open_meeting(self, _mid): pass
    def notify_data_changed(self): pass
    def refresh_account_card(self): pass
    def set_sidebar_side(self, _side): pass


def _theme(cfg):
    theme = ThemeController(cfg)
    theme.apply()
    return theme


def shown(text: str) -> str:
    """What Qt actually draws for a button or menu label: "&x" is a keyboard
    mnemonic (the & disappears), "&&" is a literal ampersand."""
    return text.replace("&&", "\0").replace("&", "").replace("\0", "&")


# ---------------------------------------------------------------------------
def test_ampersand(app) -> None:
    print("== '&' in project names and meeting titles is shown ==")
    # Qt reads "&" in button and menu text as "underline the next letter", so a
    # project called R&D showed as "RD" on Home's chips and in every Move menu,
    # and a meeting called "Q&A" lost its & on Ask's source chips and history.
    cfg = Config()
    repo = new_repo()
    rd = repo.create_folder("R&D", "#22C55E")
    m = repo.create(date_text="d", date_iso="2026-12-07", attendees=[], folder_id=rd.id)
    repo.update(m.id, title="Q&A with Sales & Marketing", status="Done",
                transcript="[00:01] Me: the launch is in March")
    theme = _theme(cfg)
    home = HomePage(_Shell(cfg), repo, cfg, theme)
    chip = home._filter_chip("R&D", 1, rd.id, icon_color="#22C55E")
    check("Home project chip", "R&D" in shown(chip.text()))

    row = MeetingRow(repo.get(m.id), theme, repo, _Shell(cfg), {rd.id: rd})
    menu = QMenu()
    row._populate_move_menu(menu)
    check("Home row's Move to project menu", "R&D" in [shown(a.text()) for a in menu.actions()])

    from meeting_notes.ui.page_detail import DetailPage
    detail = DetailPage(_Shell(cfg), repo, cfg, theme)
    detail.load(m.id)
    check("meeting page's Move to project menu",
          "R&D" in [shown(a.text()) for a in detail.move_menu.actions()])

    from meeting_notes.qa.ask import Answer
    from meeting_notes.ui.page_ask import AskPage
    ask_page = AskPage(_Shell(cfg), repo, cfg, theme)
    ask_page._render_answer(Answer("March.", citations=[{
        "meeting_id": m.id, "title": "Q&A with Sales & Marketing", "date_text": "d",
        "timestamp": "[00:01]", "quote": "the launch is in March"}]))
    labels = [shown(b.text()) for b in ask_page.findChildren(QPushButton)]
    check("Ask source chip", any("Q&A with Sales & Marketing" in t for t in labels))
    repo.close()


def test_todo_count(app) -> None:
    print("== the to-do card covers every open item ==")
    # The card gathered at most 40 items, then called that "all": with 60 open
    # it said "40 pending action items", and Mark all done / Clear all ("Delete
    # all 40 ...") quietly left the rest for another round.
    cfg = Config()
    repo = new_repo()
    for i in range(30):
        m = repo.create(date_text="d", date_iso="2026-12-07", attendees=[])
        repo.update(m.id, title=f"M{i}", status="Done", notes_json=json.dumps({
            "title": f"M{i}", "summary": "s", "attendees": [], "sections": [],
            "action_items": [{"task": f"a{i}", "done": False, "confirmed": True},
                             {"task": f"b{i}", "done": False, "confirmed": True}]}))
    home = HomePage(_Shell(cfg), repo, cfg, _theme(cfg))
    pending = home._gather_pending(repo.list())
    check("all 60 open items are counted", len(pending) == 60)
    home.refresh()
    settle(app)
    check("and all 60 are what Mark all done / Clear all act on", len(home._dash_pending) == 60)
    repo.close()


def test_templates(app) -> None:
    print("== a template typed into Settings is saved, whichever Save you press ==")
    # The little editor has its own "Save this one", which only updated the
    # widget; the page's "Save changes" only read what that button had stored.
    # So typing a template and pressing "Save changes" said "Saved" and kept
    # nothing, and "Save this one" alone was lost on the next launch.
    cfg = Config()
    saved = (page_settings.dev.list_input_devices, page_settings.dev.list_loopback_devices)
    page_settings.dev.list_input_devices = lambda: []
    page_settings.dev.list_loopback_devices = lambda: []
    try:
        page = page_settings.SettingsPage(_Shell(cfg), new_repo(), cfg, _theme(cfg))
        mgr = page.templates_mgr
        mgr.name.setText("Sales call")
        mgr.text.setPlainText("Focus on objections.")
        page._save()
        check("Save changes keeps a template that was only typed",
              Config.load().templates == [{"name": "Sales call", "instructions": "Focus on objections."}])

        mgr.name.setText("Sales")  # rename the selected entry
        page._save()
        check("renaming it renames it (no duplicate left behind)",
              [t["name"] for t in Config.load().templates] == ["Sales"])

        mgr.new_btn.click()
        mgr.name.setText("Standup")
        mgr.text.setPlainText("Three bullets per person.")
        mgr.save_btn.click()  # the editor's own button, and nothing else
        check("Save this one is saved for real",
              [t["name"] for t in Config.load().templates] == ["Sales", "Standup"])

        amgr = page.actions_mgr
        amgr.new_btn.click()
        amgr.name.setText("Risks")
        amgr.text.setPlainText("List the risks raised.")
        page._save()
        check("the same goes for saved AI actions",
              {"name": "Risks", "prompt": "List the risks raised."} in Config.load().ai_actions)
    finally:
        page_settings.dev.list_input_devices, page_settings.dev.list_loopback_devices = saved

    lone = NamedListManager([{"name": "A", "instructions": "x"}])
    lone.commit_pending()
    check("nothing typed, nothing changed", lone.items() == [{"name": "A", "instructions": "x"}])


def test_device_save(app) -> None:
    print("== saving Settings leaves the saved microphone alone ==")
    # The Audio pickers are filled once, when Settings is built. "Save changes"
    # wrote whatever they showed back to the config: "System default" if your
    # headset happened to be unplugged at launch (wiping the saved mic), or the
    # launch-time device after the Record page had saved a newer choice.
    cfg = Config()
    cfg.mic_device_name = "AirPods Pro"  # saved, but in its case at launch
    cfg.loopback_device_name = "Speakers"
    mics = [AudioDevice(0, "MacBook Pro Microphone", 1, 48000, False, True),
            AudioDevice(1, "USB Headset", 1, 48000, False)]
    loops = [AudioDevice(2, "Speakers", 2, 48000, True, True)]
    saved = (page_settings.dev.list_input_devices, page_settings.dev.list_loopback_devices)
    page_settings.dev.list_input_devices = lambda: list(mics)
    page_settings.dev.list_loopback_devices = lambda: list(loops)
    try:
        page = page_settings.SettingsPage(_Shell(cfg), new_repo(), cfg, _theme(cfg))
        page._save()
        check("a mic that was unplugged at launch is still the saved one",
              cfg.mic_device_name == "AirPods Pro")
        cfg.mic_device_name = "USB Headset"  # the Record page saved this while recording
        page._save()
        check("a device chosen on the Record page isn't reverted", cfg.mic_device_name == "USB Headset")
        check("system audio is untouched too", cfg.loopback_device_name == "Speakers")

        idx = page.mic_combo.findData("MacBook Pro Microphone")
        page.mic_combo.setCurrentIndex(idx)
        page.mic_combo.activated.emit(idx)  # chosen by hand, here in Settings
        page._save()
        check("a mic picked in Settings is saved", cfg.mic_device_name == "MacBook Pro Microphone")
    finally:
        page_settings.dev.list_input_devices, page_settings.dev.list_loopback_devices = saved


def test_list_cap(app) -> None:
    print("== more than 500 meetings ==")
    # repo.list() stopped at the newest 500. Home, every project page, the
    # sidebar counts and search all read that list, so meeting 501 and older
    # were in no list at all: search found them and then dropped them.
    repo = new_repo()
    repo.conn.executemany(
        "INSERT INTO meetings (title, date_text, date_iso, attendees, status) "
        "VALUES (?, 'd', ?, '[]', 'Done')",
        [(f"M{i}", f"2025-{1 + i % 12:02d}-{1 + i % 28:02d}") for i in range(505)])
    repo.conn.commit()
    check("every meeting is listed", len(repo.list()) == 505)
    check("an explicit limit still limits", len(repo.list(limit=10)) == 10)
    repo.close()


def test_plus_settings(app) -> None:
    print("== Earshot Plus: language, templates and AI actions can be changed ==")
    # Signing in to Plus removes the Transcription and AI panes (Plus runs
    # both), and with them every control that still applies on Plus: the
    # language (stuck on "en"), auto-transcribe, auto-notes, custom
    # instructions, prep-brief mode, note templates and saved AI actions.
    cfg = Config()
    cfg.account_mode, cfg.cloud_token = "cloud", "device-token"
    cfg.anthropic_api_key = "sk-keep-me"  # must survive a save made while on Plus
    from meeting_notes.transcription import earshot_client

    def no_network(*_a, **_k):  # the Account + Plans cards fetch /v1/me when signed in
        raise earshot_client.CloudError("offline (test)")

    saved = (page_settings.dev.list_input_devices, page_settings.dev.list_loopback_devices,
             earshot_client.get_me)
    page_settings.dev.list_input_devices = lambda: []
    page_settings.dev.list_loopback_devices = lambda: []
    earshot_client.get_me = no_network
    try:
        page = page_settings.SettingsPage(_Shell(cfg), new_repo(), cfg, _theme(cfg))
        check("there is a pane for them", "notes" in page._pane_widgets)
        check("provider panes stay hidden on Plus",
              "transcription" not in page._pane_widgets and "ai" not in page._pane_widgets)
        page.language.setText("de")
        page.auto_summary.setChecked(False)
        page.ci_toggle.setChecked(True)
        page.ci_text.setPlainText("British English.")
        page.templates_mgr.name.setText("Sales call")
        page.templates_mgr.text.setPlainText("Focus on objections.")
        page._save()
        got = Config.load()
        check("language saved", got.whisper_language == "de")
        check("auto-notes saved", got.auto_summary is False)
        check("custom instructions saved",
              got.custom_instructions_enabled and got.custom_instructions == "British English.")
        check("template saved", [t["name"] for t in got.templates] == ["Sales call"])
        check("self-hosted keys are left exactly as they were", got.anthropic_api_key == "sk-keep-me")
        settle(app)
        from meeting_notes.ui import workers
        workers.join_all(5000)  # the stubbed /v1/me lookups
        settle(app)
    finally:
        (page_settings.dev.list_input_devices, page_settings.dev.list_loopback_devices,
         earshot_client.get_me) = saved


def test_rf64(app) -> None:
    print("== recordings past the 4 GB WAV limit ==")
    # A WAV file's size fields are 32-bit. The stereo meeting file passes 4 GB
    # at about 6 h 13 m; it then reads back shorter than it was written, the
    # check after saving fails, and that meeting can never be saved, recovered
    # or transcribed (every launch retries and fails the same way). Files that
    # would not fit are written as RF64, the same format with 64-bit sizes.
    tmp = Path(tempfile.mkdtemp())
    rate, secs = 48000, 2
    tone = (np.sin(np.linspace(0, 200, rate * secs)) * 8000).astype(np.int16)

    def spool(folder: str) -> tuple[writer.RecordingSpool, Path]:
        d = tmp / folder
        d.mkdir()
        (d / "spool_me.raw").write_bytes(tone.tobytes())
        (d / "spool_them.raw").write_bytes(tone[: rate].tobytes())  # shorter: gets padded
        return writer.RecordingSpool(
            me=writer.SpoolInfo(str(d / "spool_me.raw"), rate, 1),
            them=writer.SpoolInfo(str(d / "spool_them.raw"), rate, 1),
            duration_secs=float(secs)), d

    normal, ndir = spool("normal")
    writer.finalize_recording(normal, ndir)
    check("an ordinary recording is still a plain WAV",
          {sf.info(str(ndir / n)).format for n in (writer.RAW_ME, writer.RAW_THEM, writer.MEETING)} == {"WAV"})

    had = getattr(writer, "_WAV_MAX_BYTES", None)
    writer._WAV_MAX_BYTES = 1000  # stand in for 4 GB so the test stays small
    try:
        big, bdir = spool("big")
        res = writer.finalize_recording(big, bdir)
        infos = {n: sf.info(str(bdir / n)) for n in (writer.RAW_ME, writer.RAW_THEM, writer.MEETING)}
        check("files that would overflow a WAV are written as RF64",
              {i.format for i in infos.values()} == {"RF64"})
        check("and read back at their full length",
              all(i.frames == res["frames"] == rate * secs for i in infos.values()))
        out = writer.prepare_for_transcription_file(bdir / writer.RAW_ME, bdir / "me_16k.flac")
        check("the transcription step reads them", sf.info(str(out)).frames == 16000 * secs)
        check("the spools are released only after that verified", not (bdir / "spool_me.raw").exists())
    finally:
        if had is None:
            delattr(writer, "_WAV_MAX_BYTES")
        else:
            writer._WAV_MAX_BYTES = had


def test_win_default_mic(app) -> None:
    print("== Windows: the default microphone is marked ==")
    # The mic list is limited to WASAPI devices, but "which one is the default"
    # was asked of PortAudio's default host API, which is MME. An MME device
    # index never matches a WASAPI one, so nothing was ever the default and
    # "pick the system default" fell through to the first device in the list.
    fake = types.ModuleType("pyaudiowpatch")
    fake.paWASAPI = 13
    devices = [
        {"index": 0, "name": "Microsoft Sound Mapper", "hostApi": 0, "maxInputChannels": 2},
        {"index": 1, "name": "Headset (MME)", "hostApi": 0, "maxInputChannels": 1},
        {"index": 4, "name": "Webcam Mic", "hostApi": 2, "maxInputChannels": 2},
        {"index": 5, "name": "Headset", "hostApi": 2, "maxInputChannels": 1},
        {"index": 6, "name": "Speakers [Loopback]", "hostApi": 2, "maxInputChannels": 2,
         "isLoopbackDevice": True},
    ]

    class _PA:
        def get_host_api_info_by_type(self, kind):
            assert kind == fake.paWASAPI
            return {"index": 2, "defaultInputDevice": 5, "defaultOutputDevice": 7}

        def get_default_input_device_info(self):
            return devices[1]  # the MME default: a different index space

        def get_device_count(self):
            return 7

        def get_device_info_by_index(self, i):
            for d in devices:
                if d["index"] == i:
                    return dict(d, defaultSampleRate=48000)
            raise OSError("no such device")

        def terminate(self):
            pass

    fake.PyAudio = _PA
    # Load a private copy of the Windows module against the fake library (on a
    # real Windows machine the genuine one is already imported), then put
    # everything back exactly as it was.
    import importlib

    import meeting_notes.audio as audio_pkg
    name = "meeting_notes.audio._devices_win"
    had_lib = sys.modules.get("pyaudiowpatch")
    had_mod = sys.modules.pop(name, None)
    had_attr = getattr(audio_pkg, "_devices_win", None)
    sys.modules["pyaudiowpatch"] = fake
    try:
        devices_win = importlib.import_module(name)
        mics = devices_win.list_input_devices()
        check("only real WASAPI microphones are listed", [d.name for d in mics] == ["Webcam Mic", "Headset"])
        check("the Windows default is the one marked default",
              [d.name for d in mics if d.is_default] == ["Headset"])
    finally:
        sys.modules.pop(name, None)
        if had_mod is not None:
            sys.modules[name] = had_mod
        if had_attr is not None:
            audio_pkg._devices_win = had_attr
        elif hasattr(audio_pkg, "_devices_win"):
            delattr(audio_pkg, "_devices_win")
        if had_lib is None:
            sys.modules.pop("pyaudiowpatch", None)
        else:
            sys.modules["pyaudiowpatch"] = had_lib


def test_update_guard(app) -> None:
    print("== Windows: no installer over a live recording ==")
    # "Download & install" refused to run while a recording or transcription
    # was going, but only on a Mac. On Windows the installer was started first
    # and it closes the running app itself, cutting the recording off.
    from meeting_notes import updater
    from meeting_notes.ui.update_dialog import UpdateDialog

    class _Theme:
        def color(self, _name):
            return "#f43f5e"

    info = updater.UpdateInfo("9.9.9", "notes", "https://example.invalid/EarshotSetup.exe")
    launched, cleaned = [], []
    saved = (updater.run_installer, updater.cleanup_download, sys.platform)
    updater.run_installer = lambda path, **_k: launched.append(path)
    updater.cleanup_download = lambda path: cleaned.append(path)
    sys.platform = "win32"
    try:
        dlg = UpdateDialog(None, _Theme(), info)
        dlg._close_app = lambda: None
        dlg._app_busy = lambda: True  # a meeting is being recorded
        dlg._on_done(("full", "C:/Temp/EarshotSetup.exe", True))
        check("the installer is not started", launched == [])
        check("the download is thrown away", cleaned == ["C:/Temp/EarshotSetup.exe"])
        check("and the dialog says to finish the recording first", "recording" in dlg.status.text())

        dlg._app_busy = lambda: False
        dlg._on_done(("full", "C:/Temp/EarshotSetup.exe", True))
        check("with nothing in progress it installs as before", launched == ["C:/Temp/EarshotSetup.exe"])
    finally:
        updater.run_installer, updater.cleanup_download, sys.platform = saved


def test_quit_update_check(app) -> None:
    print("== quitting while the update check is stuck ==")
    # On a network that swallows the request (a captive portal), the startup
    # update check can sit for many seconds. Quit waited three and carried on,
    # leaving a live thread behind, which Qt answers by aborting the process:
    # "Earshot quit unexpectedly".
    from meeting_notes.ui.shell import Shell

    class _Stuck:
        def __init__(self):
            self.stopped = False

        def isRunning(self):
            return not self.stopped

        def wait(self, _ms):
            return self.stopped

        def terminate(self):
            self.stopped = True

    from PySide6.QtWidgets import QMessageBox

    from meeting_notes.ui import shell as shell_mod

    class _Yes:  # the close guard's "Quit anyway?" must never open for real in a test
        StandardButton = QMessageBox.StandardButton

        @staticmethod
        def question(*_a, **_k):
            return QMessageBox.StandardButton.Yes

    cfg = Config()
    repo = new_repo()
    shell = Shell(repo, cfg, _theme(cfg))
    stuck = _Stuck()
    shell._update_worker = stuck
    real_box = shell_mod.QMessageBox
    shell_mod.QMessageBox = _Yes
    try:
        shell.close()
        settle(app)
        check("the stalled check is stopped before the app exits", stuck.stopped)
    finally:
        shell_mod.QMessageBox = real_box
        repo.close()


SECTIONS = {
    "ampersand": test_ampersand,
    "todo_count": test_todo_count,
    "templates": test_templates,
    "device_save": test_device_save,
    "list_cap": test_list_cap,
    "plus_settings": test_plus_settings,
    "rf64": test_rf64,
    "win_default_mic": test_win_default_mic,
    "update_guard": test_update_guard,
    "quit_update_check": test_quit_update_check,
}


def main() -> int:
    app = QApplication.instance() or QApplication([])
    wanted = sys.argv[1:] or list(SECTIONS)
    for name in wanted:
        SECTIONS[name](app)
    print("\nSETTINGS + AUDIO FIX TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
