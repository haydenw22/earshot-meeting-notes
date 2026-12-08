"""Keeps the user's calendars loaded so the Record page and the call prompt
can tell which meeting is on now. One per app, owned by the Shell.

Feeds are fetched on a plain daemon thread (never the UI thread): shortly
after startup, every 15 minutes, and whenever the list of calendars changes.
Results come back through a queued signal. Each run fetches every feed; a feed
that fails keeps its last good events and records its error, which the
Integrations page shows next to it.
"""
from __future__ import annotations

import datetime as dt
import threading
from typing import Optional

from PySide6.QtCore import QObject, QTimer, Signal

from ..integrations import calendar_feed as cf


class CalendarService(QObject):
    updated = Signal()
    _finished_sig = Signal(object, object, object)   # (urls, {url: Calendar}, {url: error})

    STARTUP_MS = 2500
    PERIOD_MS = 15 * 60 * 1000

    def __init__(self, cfg, parent=None, *, transport=None):
        super().__init__(parent)
        self.cfg = cfg
        self._transport = transport          # tests: an httpx.MockTransport
        self._calendars: dict[str, cf.Calendar] = {}
        self.errors: dict[str, str] = {}
        self.last_refresh: Optional[dt.datetime] = None
        self._thread: Optional[threading.Thread] = None
        self._pending = False
        self._closing = False
        self._timer = QTimer(self)
        self._timer.setInterval(self.PERIOD_MS)
        self._timer.timeout.connect(self.refresh)
        self._finished_sig.connect(self._on_finished)

    # ---------------------------------------------------------- lifecycle ----
    def start(self) -> None:
        self._timer.start()
        if self.has_feeds():
            QTimer.singleShot(self.STARTUP_MS, self.refresh)

    def shutdown(self) -> None:
        self._closing = True
        self._timer.stop()

    def has_feeds(self) -> bool:
        return bool(self.cfg.calendar_urls())

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    # ------------------------------------------------------------- refresh ----
    def refresh(self) -> None:
        """Fetch every feed again (in the background). A call during a run
        queues exactly one more run, so a just-added calendar is never missed."""
        if self._closing:
            return
        urls = self.cfg.calendar_urls()
        if not urls:
            self._calendars.clear()
            self.errors.clear()
            self.updated.emit()
            return
        if self.is_running():
            self._pending = True
            return
        transport = self._transport

        def run():
            cals, errs = {}, {}
            now = dt.datetime.now(dt.timezone.utc)
            for url in urls:
                try:
                    cals[url] = cf.load(url, now=now, transport=transport)
                except cf.CalendarError as e:
                    errs[url] = str(e)
                except Exception as e:  # a malformed feed must never kill the thread
                    errs[url] = f"Couldn't read that calendar: {e}"
            try:
                self._finished_sig.emit(urls, cals, errs)
            except RuntimeError:
                pass  # app quitting: the service is gone

        self._thread = threading.Thread(target=run, name="earshot-calendar", daemon=True)
        self._thread.start()

    def _on_finished(self, urls, cals, errs) -> None:
        self._thread = None
        current = set(self.cfg.calendar_urls())
        for url in list(self._calendars):
            if url not in current:
                del self._calendars[url]
        for url, cal in cals.items():
            if url in current:
                self._calendars[url] = cal
        self.errors = {u: e for u, e in errs.items() if u in current}
        self.last_refresh = dt.datetime.now(dt.timezone.utc)
        self.updated.emit()
        if self._pending or set(urls) != current:
            self._pending = False
            self.refresh()

    # --------------------------------------------------------------- reads ----
    def calendar_name(self, url: str) -> str:
        cal = self._calendars.get(url)
        return cal.name if cal else ""

    def events(self) -> list:
        return cf.merge([self._calendars[u] for u in self.cfg.calendar_urls() if u in self._calendars])

    def current_event(self, now: Optional[dt.datetime] = None, *, exclude=()) -> Optional[cf.Event]:
        return cf.pick_current(self.events(), now, exclude=exclude)

    def today(self, day: Optional[dt.date] = None) -> list:
        return cf.events_on(self.events(), day)

    def set_calendars_for_test(self, calendars: dict) -> None:
        """Tests: put parsed calendars in place without fetching."""
        self._calendars = dict(calendars)
        self.updated.emit()
