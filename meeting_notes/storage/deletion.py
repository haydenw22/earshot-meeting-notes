"""Delete a meeting and its recording folder, honestly.

The old flow removed files with ignore_errors=True and then deleted the
database row no matter what: a locked or undeletable file silently left
sensitive audio on disk while the app reported success and forgot where the
files were. Deletion now verifies the folder is actually gone BEFORE the row is
removed; on failure the meeting stays in the library with the folder and error
reported, so the user can fix the cause and retry (or open the folder).

A meeting with a public share link has a third copy, on Earshot's servers.
Deleting the meeting used to leave that page online, and "Stop sharing" lived
on the meeting that was now gone, so nothing in the app could ever remove it.
The page is now taken down first; if that fails the meeting is kept and the
caller is told why (ui/delete_flow.py lets the user go ahead anyway).

One shared implementation for the Home row menu and the Detail page, so the two
paths can't drift apart again.
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DeleteResult:
    ok: bool
    error: str = ""   # one-line reason it could not be removed
    folder: str = ""  # the folder that still holds files, when not ok
    share_url: str = ""  # the public page that is still online, when THAT stopped it


def is_recording_folder(path: str, meeting_id: int | None = None) -> bool:
    """Guard rmtree: only ever touch a per-meeting folder (defends against a
    tampered or mis-set audio_dir turning Delete into arbitrary recursive
    deletion). That is one under the current recordings root, or this
    meeting's own meeting_NNNNNN folder wherever an earlier recordings
    location put it: after the folder is changed in Settings, older meetings
    still live in the old one."""
    from ..paths import recordings_dir
    try:
        raw = Path(path)
        p = raw.resolve()
        if (meeting_id is not None and p.name == f"meeting_{meeting_id:06d}"
                and not raw.is_symlink()):
            return True
        root = recordings_dir().resolve()
        return root in p.parents and p.name.startswith("meeting_")
    except OSError:
        return False


def _take_down_public_page(m, cfg) -> str:
    """Remove the meeting's public share page. Returns "" once it is gone, or
    the reason it is still online."""
    token = (getattr(cfg, "cloud_token", "") or "").strip() if cfg is not None else ""
    if not token:
        return "You're not signed in to Earshot Plus on this computer."
    from ..notes import share_link
    try:
        share_link.unpublish(int(m.id), base_url=cfg.cloud_api_base, token=token, timeout=12.0,
                             library_id=share_link.library_id(cfg), share_url=m.share_url or "")
    except Exception as e:  # CloudError carries friendly copy; anything else, its text
        return str(e) or e.__class__.__name__
    return ""


def delete_meeting(repo, meeting_id: int, cfg=None, *, leave_share_online: bool = False) -> DeleteResult:
    """Take down the meeting's public page (if it has one), remove its
    recording folder (audio + screenshots + spools) and then its database row.
    The row is only removed once the page and the files are verifiably gone; a
    failure keeps the meeting so nothing is orphaned. `leave_share_online` is
    the user's explicit "delete it anyway" after the page could not be removed."""
    m = repo.get(meeting_id)
    folder = m.audio_dir or ""
    if m.status == "Recording":
        # Its audio is still being written; deleting the row now would leave
        # the finished recording in a folder no meeting points to.
        return DeleteResult(False, error="it is still being recorded. Stop the recording first.",
                            folder=folder)
    if m.share_url and not leave_share_online:
        why = _take_down_public_page(m, cfg)
        if why:
            return DeleteResult(False, error=why, share_url=m.share_url)
        # gone from the web even if the files below turn out to be locked
        repo.update(meeting_id, share_url=None)
    if folder and os.path.isdir(folder) and is_recording_folder(folder, meeting_id):
        err = ""
        try:
            shutil.rmtree(folder)
        except OSError as e:
            err = str(e)
        if os.path.exists(folder):  # verify: rmtree can partially succeed
            return DeleteResult(False, error=err or "some files could not be removed",
                                folder=folder)
    repo.delete(meeting_id)
    return DeleteResult(True)
