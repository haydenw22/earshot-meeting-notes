"""Integrations page: connect Earshot to the tools you already use.

Calendar (private iCal links: names recordings and fills in attendees), Slack
(an Incoming Webhook: posts notes to a channel), Notion (an internal
integration: one page per meeting in a database), Todoist and the automation
webhook. Same save-button pattern as Settings: fields hold live edits, "Save
changes" commits them to cfg. The calendar list is the exception: adding or
removing a calendar checks the link and saves straight away, because a
calendar only appears in the list once it has been read.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .widgets import Card, calm_scroll_children, clear_layout, run_connection_test
from .workers import FuncWorker

SLACK_HELP_URL = "https://api.slack.com/messaging/webhooks"
NOTION_INTEGRATIONS_URL = "https://www.notion.so/profile/integrations"


class IntegrationsPage(QWidget):
    def __init__(self, shell, repo, cfg, theme):
        super().__init__()
        self.shell = shell
        self.repo = repo
        self.cfg = cfg
        self.theme = theme
        self._build()
        # scrolling the page must never change a control it passes over
        calm_scroll_children(self)
        cal = getattr(shell, "calendar", None)
        if cal is not None and hasattr(cal, "updated"):
            cal.updated.connect(self._render_calendars)

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(40, 28, 40, 28)
        root.setSpacing(16)

        head = QLabel("Integrations")
        head.setObjectName("H1")
        root.addWidget(head)
        sub = QLabel("Connect Earshot to the tools you already use.")
        sub.setObjectName("Muted")
        root.addWidget(sub)

        outer_w = QWidget()
        outer = QVBoxLayout(outer_w)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(2, 16, 2, 2)
        lay.setSpacing(16)
        scroll.setWidget(host)
        outer.addWidget(scroll)
        root.addWidget(outer_w, 1)

        lay.addWidget(self._calendar_card())
        lay.addWidget(self._slack_card())
        lay.addWidget(self._notion_card())
        lay.addWidget(self._todoist_card())
        lay.addWidget(self._webhook_card())
        lay.addStretch(1)

        bar = QHBoxLayout()
        bar.addStretch(1)
        self.save_btn = QPushButton("Save changes")
        self.save_btn.setProperty("variant", "primary")
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.clicked.connect(self._save)
        bar.addWidget(self.save_btn)
        root.addLayout(bar)

        self.apply_theme()
        self._render_calendars()

    def _card(self, title: str, subtitle: str = "") -> tuple[Card, QVBoxLayout]:
        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(22, 18, 22, 20)
        cl.setSpacing(12)
        t = QLabel(title)
        t.setObjectName("H3")
        cl.addWidget(t)
        if subtitle:
            s = QLabel(subtitle)
            s.setObjectName("Muted")
            s.setWordWrap(True)
            cl.addWidget(s)
        return card, cl

    @staticmethod
    def _form() -> QFormLayout:
        """A form whose fields fill the card. macOS's native form style keeps
        fields at their size hint and right-aligns the labels, which squeezed
        a long link into a narrow box."""
        form = QFormLayout()
        form.setSpacing(10)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        form.setFormAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        return form

    @staticmethod
    def _help(html: str) -> QLabel:
        lbl = QLabel(html)
        lbl.setObjectName("Faint")
        lbl.setWordWrap(True)
        lbl.setTextFormat(Qt.TextFormat.RichText)
        lbl.setOpenExternalLinks(True)
        return lbl

    def _result_row(self, button_text: str, slot) -> tuple[QPushButton, QLabel, QHBoxLayout]:
        row = QHBoxLayout()
        btn = QPushButton(button_text)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(slot)
        label = QLabel("")
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        row.addWidget(btn)
        row.addWidget(label, 1)
        return btn, label, row

    def _run_check(self, button: QPushButton, label: QLabel, probe, *, busy: str) -> None:
        """Run `probe() -> str` off the GUI thread: its text on success, the
        error's message on failure."""
        button.setEnabled(False)
        label.setStyleSheet("")
        label.setText(busy)
        worker = FuncWorker(lambda _p: probe())

        def show(ok: bool, text: str) -> None:
            try:
                label.setText(("✓ " if ok else "✗ ") + text)
                label.setStyleSheet(
                    f"color:{self.theme.color('primary' if ok else 'danger')}; font-weight:600;")
                button.setEnabled(True)
            except RuntimeError:
                pass  # the page was torn down while the check ran

        worker.done.connect(lambda text: show(True, str(text)))
        worker.failed.connect(lambda msg: show(False, str(msg)))
        self._check_worker = worker  # keep a reference; tests wait on it
        worker.start()

    # ---------- Calendar ----------
    def _calendar_card(self) -> Card:
        card, cl = self._card(
            "Calendar",
            "When you start recording, Earshot names the meeting after the event on your "
            "calendar and fills in who's attending. It reads your calendar's private iCal "
            "link (Google, Outlook and iCloud all have one) and never changes anything in "
            "your calendar.",
        )
        cl.addWidget(self._help(
            "<b>Google Calendar:</b> Settings, choose the calendar, Integrate calendar, then "
            "copy the <i>Secret address in iCal format</i>.<br>"
            "<b>Outlook:</b> Settings, Calendar, Shared calendars, Publish a calendar, then "
            "copy the ICS link.<br>"
            "<b>iCloud:</b> share the calendar as a Public Calendar and copy its link."))
        self.cal_list_box = QVBoxLayout()
        self.cal_list_box.setSpacing(6)
        cl.addLayout(self.cal_list_box)
        add = QHBoxLayout()
        self.cal_url = QLineEdit()
        self.cal_url.setEchoMode(QLineEdit.EchoMode.Password)  # the link is a secret
        self.cal_url.setPlaceholderText("Paste a private iCal link (https://… or webcal://…)")
        self.cal_url.returnPressed.connect(self._add_calendar)
        self.cal_add_btn = QPushButton("Add calendar")
        self.cal_add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cal_add_btn.clicked.connect(self._add_calendar)
        add.addWidget(self.cal_url, 1)
        add.addWidget(self.cal_add_btn)
        cl.addLayout(add)
        self.cal_status = QLabel("")
        self.cal_status.setWordWrap(True)
        self.cal_status.setTextFormat(Qt.TextFormat.PlainText)
        self.cal_status.setVisible(False)
        cl.addWidget(self.cal_status)
        self.cal_use_title = QCheckBox("Name each recording after its calendar event "
                                       "(otherwise the AI writes a title)")
        self.cal_use_title.setChecked(self.cfg.calendar_use_title)
        cl.addWidget(self.cal_use_title)
        return card

    def _render_calendars(self) -> None:
        try:
            clear_layout(self.cal_list_box)
        except RuntimeError:
            return
        svc = getattr(self.shell, "calendar", None)
        feeds = [f for f in (self.cfg.calendar_feeds or []) if isinstance(f, dict) and f.get("url")]
        for feed in feeds:
            url = feed["url"]
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(10)
            name = (svc.calendar_name(url) if svc is not None else "") or feed.get("name") \
                or "Calendar"
            name_lbl = QLabel(name)
            name_lbl.setTextFormat(Qt.TextFormat.PlainText)
            name_lbl.setStyleSheet("font-weight:600;")
            rl.addWidget(name_lbl)
            err = svc.errors.get(url) if svc is not None else None
            if err:
                state = QLabel(err)
                state.setStyleSheet(f"color:{self.theme.color('danger')};")
            else:
                from ..integrations.calendar_feed import host_of
                state = QLabel(host_of(url))
                state.setObjectName("Faint")
            state.setTextFormat(Qt.TextFormat.PlainText)
            state.setWordWrap(True)
            rl.addWidget(state, 1)
            remove = QPushButton("Remove")
            remove.setCursor(Qt.CursorShape.PointingHandCursor)
            remove.clicked.connect(lambda _c=False, u=url: self._remove_calendar(u))
            rl.addWidget(remove)
            self.cal_list_box.addWidget(row)
        if not feeds:
            none = QLabel("No calendars connected.")
            none.setObjectName("Faint")
            self.cal_list_box.addWidget(none)

    def _add_calendar(self) -> None:
        from ..integrations import calendar_feed as cf
        raw = self.cal_url.text().strip()
        try:
            url = cf.normalize_url(raw)
        except cf.CalendarError as e:
            self._calendar_status(False, str(e))
            return
        if url in self.cfg.calendar_urls():
            self._calendar_status(False, "That calendar is already connected.")
            return
        self.cal_add_btn.setEnabled(False)
        self.cal_status.setVisible(True)
        self.cal_status.setStyleSheet("")
        self.cal_status.setText("Reading the calendar…")
        transport = getattr(self, "_calendar_transport", None)  # tests

        def job(_p):
            cal = cf.load(url, transport=transport)
            return cal.name, len(cf.events_on(cal.events))

        def done(result):
            name, today = result
            feeds = [f for f in (self.cfg.calendar_feeds or []) if isinstance(f, dict)]
            feeds.append({"url": url, "name": name})
            self.cfg.calendar_feeds = feeds
            self.cfg.save()
            self.cal_url.clear()
            self.cal_add_btn.setEnabled(True)
            when = (f"{today} meeting{'s' if today != 1 else ''} on it today"
                    if today else "nothing on it today")
            self._calendar_status(True, f"Added “{name}”: {when}.")
            self._render_calendars()
            svc = getattr(self.shell, "calendar", None)
            if svc is not None:
                svc.refresh()

        def failed(msg):
            self.cal_add_btn.setEnabled(True)
            self._calendar_status(False, msg)

        worker = FuncWorker(job)
        worker.done.connect(done)
        worker.failed.connect(failed)
        self._calendar_worker = worker
        worker.start()

    def _remove_calendar(self, url: str) -> None:
        self.cfg.calendar_feeds = [f for f in (self.cfg.calendar_feeds or [])
                                   if not (isinstance(f, dict) and f.get("url") == url)]
        self.cfg.save()
        self._calendar_status(True, "Calendar removed.")
        self._render_calendars()
        svc = getattr(self.shell, "calendar", None)
        if svc is not None:
            svc.refresh()

    def _calendar_status(self, ok: bool, text: str) -> None:
        self.cal_status.setVisible(True)
        self.cal_status.setText(text)
        self.cal_status.setStyleSheet(
            f"color:{self.theme.color('primary' if ok else 'danger')}; font-weight:600;")

    # ---------- Slack ----------
    def _slack_card(self) -> Card:
        card, cl = self._card(
            "Slack",
            "Post a meeting's notes to a Slack channel: the summary, action items and "
            "topics. In Slack, create an app with Incoming Webhooks turned on, add a webhook "
            "for the channel, and paste its link here.",
        )
        cl.addWidget(self._help(f'<a href="{SLACK_HELP_URL}">How to make a Slack webhook</a>'))
        form = self._form()
        self.slack_url = QLineEdit(self.cfg.slack_webhook_url)
        self.slack_url.setEchoMode(QLineEdit.EchoMode.Password)  # anyone with it can post
        self.slack_url.setPlaceholderText("https://hooks.slack.com/services/…  (blank = off)")
        form.addRow("Webhook link", self.slack_url)
        cl.addLayout(form)
        self.slack_auto = QCheckBox("Post every meeting automatically when its notes are ready")
        self.slack_auto.setChecked(self.cfg.slack_auto_post)
        cl.addWidget(self.slack_auto)
        note = QLabel("Otherwise, post a meeting from its page with Send to, then Post to Slack.")
        note.setObjectName("Faint")
        note.setWordWrap(True)
        cl.addWidget(note)
        self.slack_test_btn, self.slack_test_label, row = self._result_row(
            "Send test message", self._test_slack)
        cl.addLayout(row)
        return card

    def _test_slack(self) -> None:
        from ..integrations import slack
        url = self.slack_url.text().strip()
        transport = getattr(self, "_slack_transport", None)  # tests

        def probe():
            slack.send_test(url, transport=transport)
            return "Test message posted. Check the channel."

        self._run_check(self.slack_test_btn, self.slack_test_label, probe, busy="Posting…")

    # ---------- Notion ----------
    def _notion_card(self) -> Card:
        card, cl = self._card(
            "Notion",
            "Add each meeting to a Notion database as its own page: the summary, action "
            "items as to-dos and the topics. The date and attendees go into the database's "
            "Date and Attendees properties when it has them.",
        )
        cl.addWidget(self._help(
            f'1. <a href="{NOTION_INTEGRATIONS_URL}">Create an internal integration</a> and '
            "copy its secret.<br>"
            "2. In Notion, open your meetings database, choose ••• then Connections, and add "
            "the integration.<br>"
            "3. Paste the secret and the database's link below."))
        form = self._form()
        self.notion_token = QLineEdit(self.cfg.notion_token)
        self.notion_token.setEchoMode(QLineEdit.EchoMode.Password)
        self.notion_token.setPlaceholderText("ntn_…  (blank = off)")
        self.notion_db = QLineEdit(self.cfg.notion_database_id)
        self.notion_db.setPlaceholderText("https://www.notion.so/…  (the database's link)")
        form.addRow("Integration secret", self.notion_token)
        form.addRow("Database", self.notion_db)
        cl.addLayout(form)
        self.notion_auto = QCheckBox("Add every meeting automatically when its notes are ready")
        self.notion_auto.setChecked(self.cfg.notion_auto_sync)
        cl.addWidget(self.notion_auto)
        self.notion_transcript = QCheckBox("Include the full transcript (folded under a toggle)")
        self.notion_transcript.setChecked(self.cfg.notion_include_transcript)
        cl.addWidget(self.notion_transcript)
        note = QLabel("A meeting already in Notion is only rewritten when you choose Update in "
                      "Notion on its page.")
        note.setObjectName("Faint")
        note.setWordWrap(True)
        cl.addWidget(note)
        self.notion_test_btn, self.notion_test_label, row = self._result_row(
            "Test connection", self._test_notion)
        cl.addLayout(row)
        return card

    def _test_notion(self) -> None:
        from ..integrations import notion
        token, database = self.notion_token.text().strip(), self.notion_db.text().strip()
        transport = getattr(self, "_notion_transport", None)  # tests

        def probe():
            return notion.describe(notion.check(token, database, transport=transport))

        self._run_check(self.notion_test_btn, self.notion_test_label, probe, busy="Connecting…")

    # ---------- Todoist ----------
    def _todoist_card(self) -> Card:
        card, tdl = self._card(
            "Todoist",
            "Send a meeting's open action items to Todoist from its page (Send to, then "
            "Action items to Todoist). Get your token from Todoist, Settings, Integrations, "
            "Developer.",
        )
        tdform = self._form()
        self.todoist_token = QLineEdit(self.cfg.todoist_token)
        self.todoist_token.setEchoMode(QLineEdit.EchoMode.Password)
        self.todoist_token.setPlaceholderText("Todoist API token  (blank = off)")
        tdform.addRow("API token", self.todoist_token)
        tdl.addLayout(tdform)
        td_row = QHBoxLayout()
        self.todoist_test_btn = QPushButton("Test connection")
        self.todoist_test_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.todoist_test_btn.clicked.connect(self._test_todoist)
        self.todoist_test_label = QLabel("")
        td_row.addWidget(self.todoist_test_btn)
        td_row.addWidget(self.todoist_test_label)
        td_row.addStretch(1)
        tdl.addLayout(td_row)
        return card

    def _test_todoist(self) -> None:
        from ..integrations import todoist
        token = self.todoist_token.text().strip()
        run_connection_test(self, self.todoist_test_btn, self.todoist_test_label, self.theme,
                            lambda: todoist.ping(token))

    # ---------- Webhook ----------
    def _webhook_card(self) -> Card:
        card, wcl = self._card(
            "Webhook",
            "POST each finished meeting as JSON to your own automation: Zapier, Make, n8n, a "
            "CRM, anything. Leave blank to turn it off. This sends data off your computer.",
        )
        wform = self._form()
        self.webhook_url = QLineEdit(self.cfg.webhook_url)
        self.webhook_url.setPlaceholderText("https://…  (blank = off)")
        self.webhook_when = QComboBox()
        self.webhook_when.addItem("After the AI summary is done", "summary")
        self.webhook_when.addItem("After transcription (raw transcript)", "transcript")
        self.webhook_when.setCurrentIndex(1 if self.cfg.webhook_when == "transcript" else 0)
        wform.addRow("URL", self.webhook_url)
        wform.addRow("Send", self.webhook_when)
        wcl.addLayout(wform)
        return card

    # ---------- save ----------
    def _save(self) -> None:
        self.cfg.webhook_url = self.webhook_url.text().strip()
        self.cfg.webhook_when = self.webhook_when.currentData() or "summary"
        self.cfg.todoist_token = self.todoist_token.text().strip()
        self.cfg.slack_webhook_url = self.slack_url.text().strip()
        self.cfg.slack_auto_post = self.slack_auto.isChecked()
        self.cfg.notion_token = self.notion_token.text().strip()
        self.cfg.notion_database_id = self.notion_db.text().strip()
        self.cfg.notion_auto_sync = self.notion_auto.isChecked()
        self.cfg.notion_include_transcript = self.notion_transcript.isChecked()
        self.cfg.calendar_use_title = self.cal_use_title.isChecked()
        self.cfg.save()
        if self.cfg.slack_webhook_url:
            from ..integrations import slack
            try:
                slack.check_url(self.cfg.slack_webhook_url)
            except slack.SlackError as e:  # saved anyway; say why it won't work
                self.slack_test_label.setText(f"✗ {e}")
                self.slack_test_label.setStyleSheet(
                    f"color:{self.theme.color('danger')}; font-weight:600;")
        self.save_btn.setText("Saved ✓")
        QTimer.singleShot(1400, lambda: self.save_btn.setText("Save changes"))

    def apply_theme(self) -> None:
        pass
