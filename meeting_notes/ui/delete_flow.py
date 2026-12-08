"""Ask, delete, report: the one Delete conversation behind the Home row menu
and the meeting page (storage/deletion.py does the work).
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from ..storage.deletion import delete_meeting


def confirm_and_delete(parent, repo, cfg, meeting_id: int) -> bool:
    """Confirm with the user and delete meeting `meeting_id`. True once it is
    gone. Callers pass the id they were opened for and never re-read it after
    this returns: the page behind a question can move to another meeting while
    the question is on screen."""
    try:
        m = repo.get(meeting_id)
    except KeyError:
        return True  # already gone
    text = "Delete this meeting and its record?"
    if m.share_url:
        text += "\n\nIts public link will stop working."
    if QMessageBox.question(parent, "Delete meeting", text) != QMessageBox.StandardButton.Yes:
        return False

    if m.share_url:  # one short network call to take the public page down
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        result = delete_meeting(repo, meeting_id, cfg)
    finally:
        if m.share_url:
            QApplication.restoreOverrideCursor()

    if not result.ok and result.share_url:
        answer = QMessageBox.question(
            parent, "The public page is still online",
            "Earshot couldn't take this meeting's public page down:\n"
            f"{result.error}\n\n"
            "Delete the meeting anyway? The page would stay online, and Earshot would "
            "have no way left to remove it.\n\n"
            "Choose No to keep the meeting. You can then stop sharing it (Share, Stop "
            "sharing) and delete it afterwards.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return False
        result = delete_meeting(repo, meeting_id, cfg, leave_share_online=True)

    if not result.ok:
        # keep the meeting: reporting success while audio stays on disk
        # would orphan sensitive files the UI no longer knows about
        QMessageBox.warning(
            parent, "Couldn't delete the recording files",
            "The meeting was kept because its files could not be deleted:\n"
            f"{result.error}\n\nFolder: {result.folder}\n\n"
            "Close anything using those files (a player, Explorer preview) "
            "and try again.")
        return False
    return True
