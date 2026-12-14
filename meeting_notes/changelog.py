"""Release history — the single source of truth.

Rendered in-app under Settings → About ("What's new") and mirrored to the
repo's CHANGELOG.md. The newest release must sit first and its version must
match meeting_notes.__version__ (enforced by tests/test_changelog.py).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Release:
    version: str
    date: str                       # ISO yyyy-mm-dd
    title: str = ""                 # short headline
    sections: tuple = ()            # ((heading, (bullet, ...)), ...)


RELEASES: tuple[Release, ...] = (
    Release(
        "0.39.2", "2026-12-14", "Notes stick to their format, so they stop failing",
        (
            ("Fixed", (
                "Notes could still fail with \"returned notes we couldn't read\", this time "
                "saying the attendees, action items or topics weren't a valid list. On some "
                "long meetings the AI wrote those lists as plain text, and 0.39.1 only caught "
                "one form of that. Earshot now has Claude keep exactly to the notes format, "
                "so a list can't arrive as text at all. Earshot Plus already has this fix on "
                "our side. This update brings it to your own Claude key, and to Ask. If a "
                "meeting already shows this error, choose Re-summarise from the More menu.",
            )),
        ),
    ),
    Release(
        "0.39.1", "2026-12-09", "Notes no longer fail when the AI sends them in the wrong shape",
        (
            ("Fixed", (
                "Notes for a meeting could fail with \"returned notes we couldn't read\" "
                "and a message about sections not being a valid list. Now and then, mostly "
                "on long meetings, the AI sends the notes' topics as a block of text instead "
                "of a list. Earshot now reads them either way, with Earshot Plus or your own "
                "Claude key. If a meeting already shows this error, choose Re-summarise from "
                "the More menu.",
            )),
        ),
    ),
    Release(
        "0.39.0", "2026-12-08", "Calendar, Slack and Notion integrations",
        (
            ("New", (
                "Calendar: connect your calendar's private iCal link under Settings, "
                "Integrations (Google Calendar, Outlook and iCloud all have one). When you "
                "start recording, Earshot names the meeting after the event that's on and "
                "fills in who's attending. The Record page shows which event it picked, and "
                "Change picks another from today's calendar, or none. The \"Record it with "
                "Earshot?\" prompt names the meeting too. Earshot only reads your calendar "
                "and never changes it.",
                "Slack: paste a Slack webhook link and post a meeting's notes to that "
                "channel: the summary, action items with owners and due dates, and each "
                "topic. Post from Send to on a meeting's page, or switch on automatic posting "
                "when notes are ready. A meeting is only ever posted automatically once.",
                "Notion: connect a Notion integration and your meetings database, and each "
                "meeting becomes a page in it, with action items as to-do checkboxes and the "
                "date and attendees filled in when the database has Date and Attendees "
                "properties. Meetings are added when their notes are ready (you can switch "
                "that off), the transcript can go in too, and Update in Notion rewrites a "
                "meeting's page with the latest notes.",
            )),
            ("Changed", (
                "On a meeting's page, \"To Todoist\" is now in a Send to menu, next to Slack "
                "and Notion.",
            )),
        ),
    ),
    Release(
        "0.38.2", "2026-12-08", "Public links from two computers no longer replace each other",
        (
            ("Fixed", (
                "Earshot Plus: if you use one account on two computers (a PC and a "
                "Mac, say, or one that was set up again from scratch), creating a "
                "public link on one could replace the page behind a link you had "
                "already sent from the other, so the people holding the old link "
                "saw a different meeting. Each computer's meetings now get their own "
                "pages. Links you have already sent keep working, and Stop sharing "
                "or deleting a meeting only takes down that meeting's own page.",
            )),
        ),
    ),
    Release(
        "0.38.1", "2026-12-08", "Todoist works again, newer AI models, and a long list of fixes",
        (
            ("Fixed", (
                "Sending action items to Todoist works again. Todoist switched off the "
                "older connection Earshot was using, so \"To Todoist\" and \"Test "
                "connection\" had started failing for everyone. Your saved token "
                "carries over.",
                "Clicking \"Show sidebar\" after collapsing it, or moving the sidebar "
                "to the other side, left the rest of the window blank until Earshot "
                "was restarted. The page now stays where it is.",
                "On a Mac, the recording overlay and the \"Record it with Earshot?\" "
                "prompt disappeared whenever another app was in front, which is the "
                "whole time you are in a call. They now stay on screen.",
                "Earshot Plus: Settings had no way to change the transcription "
                "language (it was stuck on English), switch automatic transcription "
                "or notes off, or edit custom instructions, note templates and saved "
                "AI actions. They are back, in a new Notes section.",
                "A meeting's page now says what went wrong when transcription or "
                "notes fail, instead of only showing a red Error label. A meeting "
                "whose notes failed no longer tells everyone to add an Anthropic key.",
                "With one of OpenAI's current models chosen under Settings, AI (the "
                "GPT-5 family and the o-series), notes, AI actions and Ask Earshot "
                "failed with an error about max_tokens or temperature. Earshot now "
                "adjusts the request to what the model accepts. Local models (Ollama, "
                "LM Studio) are sent exactly what they were before.",
                "With one of Claude's newest models typed into Settings (Sonnet 5.5, "
                "Opus 5.5), notes and Ask Earshot failed with an error about "
                "tool_choice. Both now work on those models. The default model was "
                "not affected.",
                "Re-transcribe now works on imported files. It used to fail at once "
                "and mark the meeting as an error.",
                "Deleting a meeting that has a public link now takes the public page "
                "down too. Before, the page stayed online and nothing in Earshot "
                "could remove it any more.",
                "If a recording finished processing while \"Delete this meeting?\" "
                "was open on another meeting, Yes could delete the new one. The same "
                "went for Stop sharing. A question now always applies to the meeting "
                "it was asked about.",
                "Sending to Todoist no longer undoes changes made to the action items "
                "while it was sending (ticking one, setting a due date).",
                "The record page keeps the template, project and microphone you "
                "chose when you come back to it, or when you press \"Record now\" on "
                "the call prompt.",
                "If the recordings drive disconnected during a meeting, Stop could "
                "save an empty recording in the default folder and lose track of the "
                "real audio. The audio is now saved where it was recorded, and "
                "recovered on the next launch if that folder can't be reached.",
                "Recordings longer than about six hours could not be saved or "
                "recovered afterwards. They now can.",
                "Saving Settings no longer forgets your saved microphone when it was "
                "unplugged at launch, or reverts a device chosen on the record page.",
                "A note template or AI action typed into Settings is now saved by "
                "either Save button. Before, \"Save changes\" said Saved and kept "
                "nothing, and renaming one left a duplicate behind.",
                "Libraries with more than 500 meetings now show every meeting on "
                "Home, in projects and in search.",
                "The to-do card stopped counting at 40. It now counts every open "
                "item, and \"Mark all done\" and \"Clear all\" act on all of them.",
                "Project names and meeting titles containing \"&\" (R&D, Q&A) are "
                "shown in full on buttons and in menus.",
                "If your computer was offline, Earshot Plus said its servers \"aren't "
                "live yet\". It now says it couldn't reach Earshot Plus and to check "
                "your internet connection.",
                "Copied notes, the exported page and share links showed \"due "
                "Overdue\" for a late action item, and \"due Today\" or \"due "
                "Tomorrow\" that were wrong a day later. They now show the date "
                "itself, for example \"due 3 Jul\". The to-do list inside Earshot "
                "still says Today, Tomorrow and Overdue.",
                "Ask Earshot on Earshot Plus now shows the time of each quote it "
                "cites, and lists every quote instead of one per meeting. A quote "
                "from a meeting that shares its title with another (a weekly sync) is "
                "no longer dropped.",
                "Ask Earshot with a local model no longer loses its sources, or "
                "searches the wrong meetings, when the model writes meeting numbers "
                "as text.",
                "Windows: the system default microphone is now recognised, so it is "
                "the one chosen when your saved microphone isn't connected.",
                "Windows: \"Download & install\" no longer starts the installer while "
                "a recording or transcription is running.",
                "Quitting while the update check was stalled (a network that never "
                "answers) could make Earshot crash on the way out.",
            )),
        ),
    ),
    Release(
        "0.38.0", "2026-11-10", "Try Earshot Plus free for 7 days, no card needed",
        (
            ("Added", (
                "Earshot Plus now starts with a 7-day free trial and no card. Create an "
                "account (or sign in to one you made earlier) and managed transcription, "
                "notes and Ask Earshot work straight away, with 10 hours of transcription "
                "included in the trial.",
                "A countdown in the sidebar shows how long your trial has left. As it "
                "ends, Earshot shows what it did for you during the trial (meetings "
                "recorded, hours captured, action items caught) and lets you keep Plus "
                "monthly or yearly in a couple of clicks. It never interrupts a "
                "recording, and \"Not now\" holds it off for a day.",
                "If a meeting can't be transcribed because the trial is over or its hours "
                "are used up, you now get that choice right away instead of an error "
                "message. Your recordings, transcripts and notes always stay on your "
                "computer, whatever you decide.",
            )),
        ),
    ),
    Release(
        "0.37.0", "2026-11-09", "Back-to-back meetings, and Mac updates without reinstalling",
        (
            ("Added", (
                "Mac updates no longer need a fresh download from the website. Most "
                "releases now arrive as a small code update (under 1 MB) that Earshot "
                "checks against its own signature, saves next to your meetings and "
                "starts the next time it opens. The app itself is never replaced, so "
                "macOS keeps your Microphone and System Audio Recording permissions. "
                "Releases that change more than Earshot's own code still update the "
                "whole app in place, now also on Macs without an Apple-signed build. "
                "Getting to this version on a Mac takes one last download from "
                "tryearshot.app; after that, updates install from inside Earshot.",
                "You can start the next meeting as soon as the last one's audio is "
                "saved, a few seconds after you press Stop. Transcription and notes "
                "for the previous meeting carry on in the background, and the call "
                "prompt offers to record your next call meanwhile.",
            )),
            ("Fixed", (
                "On a Mac, starting a second meeting failed until Earshot was quit "
                "and reopened when your headset had reconnected in between (AirPods "
                "back from the case): macOS gives a reconnected device a new identity "
                "and Earshot kept the old one. Earshot now re-reads your audio "
                "devices every time you start a recording, and tells you which one is "
                "missing if it really is gone.",
                "Opening the recording page while the last meeting was still being "
                "transcribed let you start a new recording that could then never be "
                "stopped, and attendees typed for the new meeting were saved onto "
                "the old one. Each meeting now keeps its own details.",
                "On a Mac, call detection counted Earshot's own microphone as a call "
                "in progress, so \"The call seems to have ended\" never appeared "
                "while recording. It now only counts other apps.",
                "On a Mac, a split-second microphone hiccup turned the recording "
                "banner red for the rest of the meeting. It now clears after ten "
                "seconds of clean audio, like the system audio side already did. A "
                "real problem saving audio still stays on screen.",
                "When your usual microphone isn't connected, Earshot now picks the "
                "system default instead of the first device in the list (which could "
                "be your iPhone).",
                "A meeting recorded on a page left open overnight got the previous "
                "day's date. Meetings are now dated when they start.",
                "If saving a recording's audio fails (for example, a full disk), the "
                "meeting no longer stays stuck on Recording; it shows the error and "
                "the audio is recovered the next time Earshot opens.",
                "Re-transcribe and Re-summarise are unavailable while a meeting is "
                "still being processed, so two runs can't overwrite each other.",
                "Deleting a meeting recorded before you changed the recordings folder "
                "now removes its audio too, instead of leaving it on disk. A meeting "
                "that is still recording can't be deleted.",
            )),
        ),
    ),
    Release(
        "0.36.1", "2026-11-09", "Notes for long meetings no longer time out",
        (
            ("Fixed", (
                "Earshot Plus notes for long meetings (about an hour or more) "
                "could fail with \"Earshot Plus returned an error (502)\": the "
                "AI takes about two minutes to summarise an hour of conversation, "
                "and the connection was being dropped before it finished. The "
                "server now keeps the connection alive while it works, so long "
                "meetings, Ask Earshot and AI actions are no longer cut off at "
                "two minutes.",
                "If the AI does fail partway through, Earshot now says so plainly "
                "and asks you to try again, instead of showing a confusing error. "
                "Messages about AI problems no longer talk about transcribing.",
            )),
        ),
    ),
    Release(
        "0.36.0", "2026-10-09", "Cloud sync for your team",
        (
            ("Added", (
                "Cloud sync (Earshot Plus): turn on \"Sync meetings to your Earshot "
                "account\" in Settings, Account to keep a copy of your meetings' "
                "notes and transcripts on your account, so your team and Claude can "
                "search them. Audio never leaves this computer. Sync is off until "
                "you turn it on.",
                "Sync runs quietly in the background: shortly after Earshot opens, a "
                "few seconds after you change a meeting or project, and every ten "
                "minutes. It never slows down recording or transcription. The "
                "Account page shows when it last synced and has a Sync now button.",
                "Keep a project private with \"Don't sync this project\" in its menu. "
                "Its meetings are removed from your account on the next sync and the "
                "project shows a small cloud-off mark in the sidebar.",
                "Turning sync off asks whether to also remove the copies already on "
                "your account. Signing out just stops syncing and leaves them there.",
                "Ask Claude about your meetings: create a Claude token on your account "
                "page at tryearshot.app/account and add Earshot to Claude Code with the "
                "command shown there. Claude can search your meetings and your team's, "
                "and read their notes, action items and transcripts.",
            )),
        ),
    ),
    Release(
        "0.35.3", "2026-07-22", "Icons render correctly on Retina Macs",
        (
            ("Fixed", (
                "Every toolbar and sidebar icon rendered as a broken squiggle "
                "on Macs whose main display is a Retina screen: the icon "
                "painter targeted physical pixels instead of logical points, "
                "so only a magnified corner of each icon was drawn. Icons now "
                "render with explicit logical bounds and are crisp on Retina "
                "and standard displays alike. Setups with a standard-DPI main "
                "display were unaffected, which is why this survived testing.",
            )),
        ),
    ),
    Release(
        "0.35.2", "2026-07-22", "Earshot for Mac: first public build",
        (
            ("Fixed", (
                "A brief system hiccup during a long Mac recording no longer "
                "raises a permanent \"audio is being lost\" alarm. Earshot now "
                "watches the capture heal itself: when audio flows cleanly for "
                "ten seconds after a momentary drop, the warning clears on its "
                "own. Real problems, like a full disk or the capture helper "
                "dying, still stay on screen and are stamped on the meeting.",
                "The system audio helper logs every capture hiccup with detail "
                "to audiotap.log inside the meeting folder, so a recording "
                "problem can be diagnosed after the fact.",
            )),
            ("Notes", (
                "This is the first published Mac build. See 0.35.0 below for "
                "everything the Mac version brings: native Apple Silicon app, "
                "microphone plus system audio capture, verified updates, call "
                "detection and the same local-first library as Windows.",
            )),
        ),
    ),
    Release(
        "0.35.1", "2026-07-20", "Renewal dates show their year",
        (
            ("Fixed", (
                "Renewal, trial and beta end dates now include the year whenever "
                "it is not the current year. A subscription ending in a future "
                "year used to render as just \"June 26\", which read as a date "
                "that had already passed.",
            )),
        ),
    ),
    Release(
        "0.35.0", "2026-07-17", "Earshot comes to the Mac",
        (
            ("Added", (
                "Earshot now runs natively on Apple Silicon Macs (macOS 14.4 or "
                "newer). Download Earshot.dmg from the release and drag Earshot to "
                "Applications.",
                "Both sides of a meeting are captured on the Mac just like on "
                "Windows: your microphone plus system audio. System audio uses "
                "Apple's own audio tap, so there is no virtual driver to install "
                "and it does not capture the screen. macOS asks once for System "
                "Audio Recording permission and once for the microphone before "
                "the first recording begins.",
                "Automatic updates work on the Mac too, with the same protection as "
                "Windows plus native platform checks: every download is verified, "
                "and the replacement must be a newer notarized Earshot build signed "
                "by the same developer. The old app is retained until the new one "
                "has launched successfully.",
                "Approximate call detection on the Mac can offer to record when an "
                "input is active while Zoom, Teams, Webex, Slack or FaceTime is open. "
                "macOS does not reveal which app owns the microphone, so browsers are "
                "excluded and the limitation is disclosed in Settings.",
            )),
            ("Notes", (
                "Your data lives in Library, then Application Support, then Earshot "
                "on the Mac. Recordings, notes and settings stay on your computer, "
                "same as on Windows.",
                "Mac builds are made to ship Developer ID signed, notarized by "
                "Apple and checked by Gatekeeper before publishing. Until "
                "Earshot's Apple Developer enrollment completes, downloads are "
                "unsigned: macOS will ask you to allow the app once under "
                "System Settings, then Privacy and Security, then Open Anyway. "
                "Unsigned builds also skip in-place auto-update (the updater "
                "only replaces a signed app with a matching signed newer one), "
                "so grab new versions from the releases page until then.",
                "Everything else carries over: transcription providers, AI notes, "
                "projects, Ask Earshot, integrations, share links and Earshot Plus.",
            )),
        ),
    ),
    Release(
        "0.34.0", "2026-07-13", "Share meetings with a link, faster action-item cleanup",
        (
            ("Added", (
                "Share now offers two options: save a standalone HTML file (stays on "
                "this PC, as before), or, with Earshot Plus, create a public link. "
                "The link hosts the notes as a branded page on tryearshot.app, "
                "reachable only by its unguessable URL: it is never listed or indexed "
                "anywhere, and the dialog is explicit that the notes leave your "
                "computer and anyone with the link can view them.",
                "Re-sharing the same meeting updates the page in place and keeps the "
                "same link. A shared meeting shows its link in the Share dialog with "
                "Copy link, Update and Stop sharing; stopping takes the page down "
                "immediately.",
                "Action items now have Keep all and Delete all buttons in the section "
                "header while AI suggestions are waiting for review, so cleaning up "
                "after a meeting takes one click instead of one per item.",
            )),
            ("Notes", (
                "Public links never include unreviewed AI suggestions: only action "
                "items you kept (or completed) appear on the page. The transcript is "
                "included only when you tick \"Include the full transcript\".",
                "Creating public links requires an Earshot Plus subscription and "
                "server release 2026-07-13 or later.",
            )),
        ),
    ),
    Release(
        "0.33.0", "2026-07-13", "Safety release: verified updates, honest failures",
        (
            ("Added", (
                "Updates are now cryptographically verified before they run. Every "
                "release publishes a SHA-256 digest next to the installer, and the app "
                "refuses to install any download that does not come from GitHub over "
                "HTTPS, look like a real Windows installer and match that digest "
                "exactly.",
                "If Earshot can no longer save audio mid-recording (disk full, "
                "recordings folder disconnected, permissions changed), a red banner "
                "appears within moments and the problem is recorded on the meeting, "
                "instead of the level meters happily bouncing while audio is silently "
                "lost.",
            )),
            ("Fixed", (
                "Closing the update window during a download now cancels the download "
                "cleanly. Previously it kept running invisibly and could still launch "
                "the installer (closing the app under you) after you had dismissed it, "
                "or crash the app on exit.",
                "Deleting a meeting now only removes it from your library once its "
                "recording files are verifiably gone. If a file is locked or "
                "undeletable, the meeting is kept and Earshot tells you exactly which "
                "folder still holds audio, so sensitive recordings can no longer be "
                "silently left behind.",
                "Sending action items to Todoist no longer duplicates tasks when one "
                "item in the batch fails: tasks created before the failure are "
                "remembered, so a retry only sends what is missing.",
                "Ask Earshot citation timestamps are now read from the transcript "
                "line where the quote actually occurs instead of trusting the AI's "
                "stated time, and citations with empty quotes are rejected.",
            )),
            ("Changed", (
                "The \"after AI summary\" webhook now fires only when a summary "
                "actually exists, including after a successful Re-summarise, and "
                "never for a failed one.",
                "The temporary 16 kHz upload copies made for transcription are "
                "deleted once transcription finishes instead of being kept forever "
                "next to the originals, saving disk space on every meeting.",
                "The Earshot Plus endpoint setting only accepts HTTPS (or a local "
                "development server), so a corrupted config file cannot quietly "
                "redirect your account token somewhere else.",
                "Links inside AI action results are display-only and no longer "
                "clickable.",
            )),
        ),
    ),
    Release(
        "0.32.2", "2026-07-10", "The ghost window flash is actually gone",
        (
            ("Fixed", (
                "The ghost window that flashed when opening Overview survived "
                "0.32.1: that release fixed one cause, but the meeting list and "
                "the To do card were also briefly shown as their own window while "
                "the page was being built. Both are fixed, and a new automated "
                "test now fails the build if any part of the app can ever appear "
                "as a stray window again.",
            )),
        ),
    ),
    Release(
        "0.32.1", "2026-07-10", "Fix the ghost window flash",
        (
            ("Fixed", (
                "A translucent ghost copy of the app could flash on screen for a "
                "split second when opening Overview or refreshing a page. Gone.",
            )),
        ),
    ),
    Release(
        "0.32.0", "2026-07-09", "Automatic updates",
        (
            ("Added", (
                "Earshot now keeps itself up to date. On launch it checks for a new "
                "version, and when one is available it shows you what's changed with a "
                "one-click \"Download & install\" button that swaps in the update and "
                "reopens the app. Your recordings and meeting database are never touched "
                "by an update.",
            )),
        ),
    ),
    Release(
        "0.31.1", "2026-07-09", "Fix crash when signing in",
        (
            ("Fixed", (
                "Signing in to Earshot Plus (entering your device code) no longer crashes "
                "the app. Switching from local to cloud mode left a stale reference to a "
                "settings button that had just been removed, raising an \"Internal C++ "
                "object already deleted\" error the first time you signed in.",
            )),
        ),
    ),
    Release(
        "0.31.0", "2026-07-08", "Ask Earshot: drafting, copy & chat history",
        (
            ("Added", (
                "Ask Earshot now saves your conversations. A new History button next to New "
                "chat lists your past chats (auto-named from your first question) so you can "
                "reopen and continue them.",
                "You can select and copy answer text, and each answer has a Copy button that "
                "puts the whole response on your clipboard — handy for pasting into a team "
                "chat or email.",
            )),
            ("Changed", (
                "Ask Earshot will now draft the emails, messages and other follow-ups your "
                "meetings call for, instead of refusing because a task was \"assigned to "
                "you\". If details are missing it fills the gaps with [brackets] for you to "
                "complete. (Earshot Plus users get this once the server updates.)",
            )),
        ),
    ),
    Release(
        "0.30.2", "2026-07-07", "Copy action items: approved only",
        (
            ("Changed", (
                "\"Copy action items\" now copies only the action items you've approved. "
                "AI suggestions you haven't kept are left out, so the to-do list you paste "
                "into Notion is clean. \"Copy all\" still shows suggestions exactly as they "
                "appear in Earshot.",
            )),
        ),
    ),
    Release(
        "0.30.1", "2026-07-07", "Bigger launch window",
        (
            ("Changed", (
                "Earshot now opens at 1800 x 1200 (clamped to fit smaller screens).",
            )),
        ),
    ),
    Release(
        "0.30.0", "2026-07-07", "Copy menu: all, action items, or summary",
        (
            ("Added", (
                "The Copy button on a meeting now offers three choices. \"Copy all\" copies "
                "the notes exactly as they look in Earshot (agenda, summary, action items and "
                "sections). \"Copy action items\" copies a Notion-ready to-do list: paste it "
                "into Notion and every item becomes a real checkbox, ticked to match Earshot. "
                "\"Copy summary\" copies the agenda and summary sections without the action "
                "items.",
            )),
        ),
    ),
    Release(
        "0.29.3", "2026-07-07", "Ask Earshot search picker shows projects",
        (
            ("Fixed", (
                "In Ask Earshot's search dropdown, meetings filed in a project looked like "
                "they were \"Uncategorized\": the list of individual meetings sat under an "
                "invisible divider with no project information. The dropdown now has clear "
                "\"Projects\" and \"A single meeting\" groups, and every filed meeting shows "
                "its project name with a project-coloured icon.",
            )),
        ),
    ),
    Release(
        "0.29.2", "2026-07-07", "Help button fixed",
        (
            ("Fixed", (
                "The sidebar Help button did nothing in 0.29.1: an internal error "
                "stopped its menu from opening. It pops up reliably again, and a test "
                "now clicks the real button so this can't quietly break twice.",
            )),
        ),
    ),
    Release(
        "0.29.1", "2026-07-07", "Icon rail, friendlier dates, snappier About",
        (
            ("Changed", (
                "Collapsing the sidebar now leaves a slim icon rail (record, import, "
                "Overview, Ask, theme, Settings, Help, account) instead of hiding it "
                "completely.",
                "Trial and renewal dates read like a human wrote them: \"July 20\" "
                "instead of \"2026-07-20\", in the sidebar card, on Plans & Billing "
                "and on the Account page.",
                "Settings, then About now shows only the three most recent releases, "
                "which keeps the page quick. A \"Full release history\" button and the "
                "Help menu's \"What's new\" open the complete changelog on GitHub.",
            )),
        ),
    ),
    Release(
        "0.29.0", "2026-07-07", "UI overhaul: unified Settings, Plans & Billing, Help Center",
        (
            ("Added", (
                "Settings is now one place for everything, with sections down the side: "
                "General, Audio, Transcription, AI, Integrations and About, plus a new "
                "ACCOUNT area. The Account and Integrations pages moved in from the sidebar.",
                "A new Plans & Billing page shows the Free and Plus plans side by side, "
                "your trial or renewal status, and this month's transcription usage.",
                "A Help button in the sidebar opens the new built-in Help Center: a "
                "getting-started guide plus tips for recording, transcription, AI notes, "
                "projects and troubleshooting.",
                "The sidebar can be collapsed with the panel button at its top, giving "
                "your notes the whole window. A floating button brings it back.",
                "A Plus or Plus Trial badge appears next to the logo when you're signed "
                "in, and a card above Settings reminds you to upgrade before a trial "
                "ends or to renew when auto-renewal is off.",
            )),
            ("Changed", (
                "Meeting notes no longer crowd the sidebar. A collapsible PROJECTS "
                "dropdown lists just your projects; clicking one opens it in the main "
                "window with all of its meetings. Notes that aren't in a project live "
                "in a built-in Uncategorized project, and every meeting row has the "
                "usual open / move / delete menu.",
                "Searching now opens a results page in the main window instead of "
                "squeezing matches into the sidebar.",
                "The app opens in a larger window (1336 x 843) so the new layout has "
                "room to breathe.",
                "The sidebar is leaner and calmer: the light/dark switch is a small "
                "button at the top, and the version number now lives in Settings.",
            )),
        ),
    ),
    Release(
        "0.28.1", "2026-07-07", "Test connection no longer freezes the app",
        (
            ("Fixed", (
                "\"Test connection\" buttons (Transcription, AI, Integrations and the setup "
                "guide) ran on the UI thread and could freeze the whole app for up to ~16 "
                "seconds against an unreachable server. They now run in the background: the "
                "button shows \"Testing…\" and the app stays responsive.",
            )),
        ),
    ),
    Release(
        "0.28.0", "2026-07-07", "Bug-hunt fixes across the app",
        (
            ("Fixed", (
                "Signing in to Earshot Plus from the first-run setup guide could leave the "
                "wizard stuck with no way forward — a successful sign-in now advances to the "
                "finish screen.",
                "Quitting the app while a transcription, summary or import was still running "
                "could crash on exit — background work is now stopped cleanly first.",
                "Dismissing a stale \"call ended\" prompt after you'd already stopped a "
                "recording could freeze the record button on \"Processing…\" — it's now a no-op.",
                "Signing out of Earshot Plus is instant and no longer briefly freezes the app "
                "when the server is unreachable, and can't error if a usage refresh was still "
                "in flight.",
                "Earshot Plus transcribes both audio channels in parallel again (it had "
                "silently gone sequential for cloud accounts, doubling the wait).",
                "The device name you type when linking a PC is now used even if you edit it "
                "before entering the code; the code screen no longer stays red after a "
                "failed-then-successful retry.",
                "Fixed a memory leak when switching account mode or re-running the setup guide.",
            )),
        ),
    ),
    Release(
        "0.27.0", "2026-07-07", "Sign-in fixed; named devices",
        (
            ("Fixed", (
                "Signing in to Earshot Plus actually completes now. Approving the code on "
                "the website worked, but the app never noticed — an internal naming clash "
                "meant the success signal never reached the handler that saves your sign-in. "
                "A test now drives the real sign-in dialog end to end so this can't regress.",
            )),
            ("Added", (
                "The sign-in code can be copied with one click (and selected with the mouse).",
                "Name each device when you link it — the name shows up in the Devices list "
                "on your account page at tryearshot.app, where you can also sign devices "
                "out remotely.",
            )),
        ),
    ),
    Release(
        "0.26.2", "2026-07-07", "Consistent sidebar rows",
        (
            ("Fixed", (
                "Meetings inside a project now look exactly like meetings in the MEETING "
                "NOTES list: one line, trimmed with \"…\", same compact height. Long titles "
                "no longer wrap into oversized rows.",
            )),
        ),
    ),
    Release(
        "0.26.1", "2026-07-07", "Earshot Plus pricing update",
        (
            ("Changed", (
                "Earshot Plus is now $9/month (was $15) — the setup guide and Account page "
                "reflect the new price.",
            )),
        ),
    ),
    Release(
        "0.26.0", "2026-07-07", "Recording indicator & sidebar polish",
        (
            ("Added", (
                "The sidebar button becomes a live recording indicator while you record: "
                "it reads \"Recording\" and the record dot pulses until you stop.",
                "Earshot Plus beta subscriptions show a proper \"Beta\" badge on the "
                "Account page.",
            )),
            ("Changed", (
                "Project rows in the sidebar now use exactly the same rounded hover pills "
                "as the meeting list below them.",
                "Removed the duplicate \"New recording\" button from the home page header "
                "— the sidebar button and the big record card already cover it.",
            )),
        ),
    ),
    Release(
        "0.25.1", "2026-07-06", "Scroll-safe settings",
        (
            ("Fixed", (
                "Scrolling a settings page (or the record/integrations pages) no longer "
                "changes whatever the wheel passes over — overlay opacity, model pickers, "
                "device dropdowns. The wheel scrolls the page; a control only responds to "
                "the wheel after you click into it.",
            )),
        ),
    ),
    Release(
        "0.25.0", "2026-07-06", "Mandatory setup guide & sidebar overhaul",
        (
            ("Changed", (
                "The first-run setup guide now runs before the app opens and must be "
                "completed — no closing it, no app in the background. The choice screen "
                "leads with Earshot Plus (recommended) while self-hosting stays free and "
                "fully supported; \"skip\" on the Plus page became \"Use my own keys "
                "instead\". The Settings re-run stays dismissable.",
                "The sidebar's PROJECTS and MEETING NOTES sections now flow in one "
                "smoothly-scrolling column instead of fighting for space with two "
                "cramped scrollbars on smaller windows.",
            )),
        ),
    ),
    Release(
        "0.24.0", "2026-07-06", "Setup guide & Earshot Plus groundwork",
        (
            ("Added", (
                "A first-run setup guide: a quick tour of what Earshot does, then a choice — "
                "self-host free forever with your own keys (guided setup with connection "
                "tests), or sign in to Earshot Plus. Re-run it anytime from Settings → General.",
                "Earshot Plus groundwork: sign in by opening tryearshot.app and entering a "
                "short code — no passwords typed into the app. In Plus mode transcription and "
                "AI run through the managed service (no keys needed), the Transcription and AI "
                "settings tabs step aside, and the Account page shows your plan, renewal date "
                "and a live usage meter with manage-billing and sign-out.",
            )),
            ("Notes", (
                "Earshot Plus servers aren't live yet — the app says so politely if you try. "
                "Self-hosting stays exactly as it was, free forever.",
            )),
        ),
    ),
    Release(
        "0.23.1", "2026-07-06", "Header icon alignment",
        (
            ("Fixed", (
                "The collapse chevrons and ⋮ menu buttons on the home page (To do card, "
                "Meetings header, and each meeting row) were pushed into a corner of their "
                "button instead of centred — they now sit properly centred in their tap "
                "targets with even spacing.",
            )),
        ),
    ),
    Release(
        "0.23.0", "2026-07-06", "Collapsible meeting list",
        (
            ("Added", (
                "The home page's meeting list has a \"Meetings\" header with a collapse toggle "
                "— fold it away to see your whole to-do list without scrolling (handy on "
                "vertical monitors, where the to-dos sit below the list). The choice is "
                "remembered between sessions.",
            )),
            ("Changed", (
                "On narrow windows the stacked layout no longer leaves a large empty gap "
                "between the meeting list and the To do card — spare space now falls below "
                "the cards instead of between them.",
            )),
        ),
    ),
    Release(
        "0.22.2", "2026-07-06", "To-dos stay visible on narrow windows",
        (
            ("Fixed", (
                "On a narrow window (e.g. a vertical monitor) the home page's To do and "
                "AI insights cards disappeared entirely. They now reflow full-width underneath "
                "the meeting list instead of hiding.",
                "Long meeting titles no longer push the home page wider than the window "
                "(content was getting clipped at the right edge on narrow screens) — row "
                "titles now shorten with \"…\" and show the full title in a tooltip.",
            )),
        ),
    ),
    Release(
        "0.22.1", "2026-07-03", "Fix online transcription (Groq / OpenAI / Mistral)",
        (
            ("Fixed", (
                "Transcribing with an online provider (Groq, OpenAI or Mistral) crashed with "
                "\"sequence item 1: expected a bytes-like object, tuple found\" and never uploaded "
                "the audio. The upload form is now built in the shape newer httpx requires, so "
                "online transcription — including re-transcribing a meeting when the home Whisper "
                "server is unreachable — works. A regression test now exercises the real upload "
                "encoder so this can't silently break again.",
            )),
        ),
    ),
    Release(
        "0.22.0", "2026-07-03", "Sidebar projects polish",
        (
            ("Changed", (
                "The PROJECTS section now flows in the sidebar like the mockup: no boxed panel, "
                "rounded hover rows, and long meeting titles wrap onto extra lines instead of "
                "being cut off with \"…\". The section takes exactly the height its content "
                "needs (and scrolls gracefully when the window is short).",
            )),
            ("Removed", (
                "The \"Meeting notes\" card in the home page's right rail — it duplicated the "
                "meeting list sitting right next to it.",
            )),
        ),
    ),
    Release(
        "0.21.0", "2026-07-03", "Home redesign, projects, due dates & accounts preview",
        (
            ("Added", (
                "The home page was redesigned: a big \"Record a new meeting\" hero card, filter "
                "chips, compact meeting rows with a ⋮ menu (Open, Move to project, Delete), and "
                "a right-hand rail with your to-do list, recent meeting notes and an AI-insights "
                "shortcut. The rail steps aside automatically on narrow windows.",
                "Action items can carry a due date. The AI only fills one in when the meeting "
                "actually states a deadline — and like every suggestion it still needs your "
                "approval. Add or change a date on any item with the little calendar button (on "
                "the meeting page or the home to-do list); chips show Overdue / Today / the date, "
                "and due dates are passed to Todoist.",
                "The to-do card shows how much you've completed and can switch between a top-6 "
                "view and everything; Mark-all-done and Clear-all moved into its ⋮ menu.",
                "New Integrations page in the sidebar: Todoist and the automation webhook moved "
                "there from Settings, with Slack, Notion and Calendar marked as coming soon "
                "(Zapier and Make already work today via the webhook).",
                "New Account page and sidebar account card: set a display name now; Earshot Cloud "
                "(sync across devices, hosted transcription) is shown as a preview — no account "
                "is required and everything stays on your PC.",
                "A light/dark toggle slider in the sidebar replaces the old theme button.",
            )),
            ("Changed", (
                "Folders are now called projects everywhere in the app (your data is unchanged).",
                "\"Home\" in the sidebar is now \"Overview\", and the header's New-recording "
                "button matches the app's indigo accent.",
            )),
            ("Fixed", (
                "The Move-to-project submenu now uses exactly the same row spacing as the More "
                "menu it opens from, so the two read as one control.",
            )),
        ),
    ),
    Release(
        "0.20.0", "2026-07-03", "Calmer call detection & menu polish",
        (
            ("Changed", (
                "Call detection no longer prompts for games, dictation tools or anything else that "
                "merely uses the microphone. Only known meeting apps trigger it (Zoom, Teams, Webex, "
                "Slack — after ~8 s), and browsers (a possible Google Meet tab) only after ~24 s of "
                "sustained mic use, so a quick voice note never interrupts you.",
                "All dropdown menus, combo lists and multi-select pickers got a visual overhaul: "
                "rounded corners, sidebar-style rounded hover pills, aligned icon columns, and clean "
                "checkbox styling. \"Move to folder\" now marks the current folder with a check in "
                "the folder's colour.",
            )),
            ("Fixed", (
                "The More button no longer shows two dropdown arrows.",
            )),
        ),
    ),
    Release(
        "0.19.0", "2026-07-03", "Webhook folder routing",
        (
            ("Added", (
                "The webhook payload now includes the meeting's folder (id, name and colour; null "
                "when unfiled), so Zapier/n8n/Make automations can route meetings by client or team. "
                "Existing payload fields are unchanged.",
            )),
        ),
    ),
    Release(
        "0.18.0", "2026-07-03", "Folders & fit-and-finish",
        (
            ("Added", (
                "Folders: organise meetings by client, team or project — colour-coded (8 colours), "
                "in their own collapsible sidebar section. Pick or create a folder when starting a "
                "recording, move meetings later (More → Move to folder, or drag-and-drop in the "
                "sidebar), and filter the home page by folder.",
                "Ask Earshot can now be scoped to a folder, a single meeting, or everything.",
                "Prep briefs have an Advanced mode (Settings → AI): choose a folder or hand-pick the "
                "past meetings the brief is built from.",
                "The home to-do list is collapsible and gained Mark-all-done and Clear-all actions.",
            )),
            ("Changed", (
                "Pick the AI model that powers the whole app — Anthropic, OpenAI (or compatible "
                "cloud), or a local server — in one place, with only the chosen provider's settings "
                "shown. Keys for every provider stay saved when you switch. Ask Earshot now follows "
                "this choice too (it was Claude-only).",
                "**Bold** text now renders properly everywhere — meeting pages, the to-do list, "
                "copied notes, shared HTML — and AI-action results (like follow-up emails) display "
                "as formatted text instead of raw markdown.",
            )),
            ("Fixed", (
                "Editing an action item no longer makes it vanish — it now edits in place, and the "
                "edit button is a proper pencil icon.",
                "The meeting-page buttons no longer squash on narrow windows (rarely-used actions "
                "moved into the More menu).",
                "Home and a meeting no longer show as selected in the sidebar at the same time.",
            )),
        ),
    ),
    Release(
        "0.17.0", "2026-07-02", "Action items you control",
        (
            ("Changed", (
                "AI-generated action items now arrive as SUGGESTIONS: keep ✓ the real ones (only "
                "those join the Home to-do dashboard and Todoist), edit ✎ any item's wording or "
                "owner, or dismiss ✕ the misses. Suggestions are marked \"(suggested)\" in copies "
                "and shares. Items on existing meetings are treated as already accepted.",
                "The default summary is much shorter — 1-2 tight sentences instead of a paragraph. "
                "(Want it longer or different? Settings → AI → Custom instructions overrides it.)",
            )),
        ),
    ),
    Release(
        "0.16.0", "2026-07-02", "Built for marathon meetings",
        (
            ("Added", (
                "No more meeting-length limits on online transcription: files over a provider's cap "
                "are automatically split at quiet moments, transcribed in parts, and stitched back "
                "with exact timestamps — a 6-hour meeting just works.",
                "Optional Opus upload format (Settings → Transcription): ~10 MB per hour of audio — "
                "about 4× smaller than FLAC — with negligible accuracy impact. Roughly 2.5 hours now "
                "fits in a single request even on capped providers.",
                "Cloud transcription now sends both channels (you + them) in parallel, roughly halving "
                "transcription wall-clock time on Groq, Mistral, OpenAI and Deepgram. (The home server "
                "processes one at a time by design, so it stays sequential.)",
            )),
            ("Changed", (
                "Echo cancellation and audio preparation now stream file-to-file with flat memory use "
                "— multi-hour recordings can no longer exhaust RAM anywhere in the pipeline. The "
                "streamed echo canceller is bit-identical to the previous implementation.",
            )),
        ),
    ),
    Release(
        "0.15.0", "2026-07-02", "Cheaper transcription options",
        (
            ("Added", (
                "One-click provider presets for online transcription: Groq Whisper large-v3-turbo "
                "(~$0.04 per hour of audio — the cheapest accurate option), Mistral Voxtral Mini "
                "(~$0.18/hr, top-tier accuracy, 3-hour uploads), Groq large-v3 and OpenAI whisper-1. "
                "Pick one in Settings → Transcription and paste that provider's key in Settings → AI.",
                "Compatibility with Mistral's stricter API (automatic parameter fallback), so "
                "Voxtral works through the same OpenAI-compatible client.",
            )),
            ("Changed", (
                "Transcription uploads are now FLAC instead of WAV — lossless but ~3× smaller, so "
                "uploads are faster everywhere and roughly 40–60 minutes of speech now fits the "
                "25 MB OpenAI/Groq cap (previously ~13 minutes).",
                "Deepgram uploads stream from disk instead of loading the whole file into memory.",
            )),
        ),
    ),
    Release(
        "0.14.0", "2026-07-02", "Todoist sync",
        (
            ("Added", (
                "Send open action items to Todoist in one click from a meeting's page — each becomes "
                "a task with the owner and meeting in its description. Items remember they've been "
                "sent, so you can never create duplicates. Connect your token in Settings → General.",
            )),
        ),
    ),
    Release(
        "0.13.0", "2026-07-02", "Pre-meeting briefs",
        (
            ("Added", (
                "\"Prep brief from past meetings\" on the recording screen: Earshot finds your related "
                "meetings (same people or template), and writes a short brief — what was decided last "
                "time, what's still open, suggested talking points — straight into the agenda box, "
                "which also gives the AI better context for this meeting's notes.",
            )),
        ),
    ),
    Release(
        "0.12.0", "2026-07-02", "Share meetings as a file",
        (
            ("Added", (
                "Share… on a meeting's page exports a beautiful, self-contained HTML file (notes, "
                "action items, optionally the full transcript) that opens in any browser — send it to "
                "anyone, no account needed. Prints cleanly to PDF too.",
            )),
        ),
    ),
    Release(
        "0.11.0", "2026-07-02", "Bring your own AI",
        (
            ("Added", (
                "Notes and AI actions can now run on ANY OpenAI-compatible model — including fully "
                "local ones via Ollama, LM Studio or vLLM — instead of Claude. Pick the provider in "
                "Settings → AI; with a local model, meetings never leave your machine at all. "
                "(Ask Earshot still uses Claude.)",
            )),
        ),
    ),
    Release(
        "0.10.0", "2026-07-02", "Never forget to record",
        (
            ("Added", (
                "Call detection: when another app starts using your microphone (Zoom, Teams, a Meet "
                "tab…), Earshot pops a small corner prompt offering to record — one click and it's "
                "rolling with your saved devices. When the call ends mid-recording, it offers to stop "
                "and process. Toggle in Settings → General; nothing is ever captured until you accept.",
            )),
        ),
    ),
    Release(
        "0.9.0", "2026-07-02", "Bulletproof recordings",
        (
            ("Changed", (
                "Recording finalisation is now streaming and crash-safe: audio is converted to WAV in "
                "small blocks (flat memory even on multi-hour meetings — previously a 2-hour call could "
                "need gigabytes of RAM and fail), every file is written atomically, and the raw capture "
                "is only deleted after the WAVs are verified on disk. A failure mid-save can no longer "
                "destroy the meeting.",
                "In-progress audio now spools into the meeting's own folder (not the system temp dir), "
                "so it lives on your chosen recordings drive.",
                "On 5.1/7.1 output devices, the other side's audio is no longer quietened by the "
                "surround downmix.",
            )),
            ("Added", (
                "Crash recovery: if Earshot (or Windows) dies mid-recording, the next launch salvages "
                "the captured audio into a playable, transcribable meeting automatically.",
            )),
        ),
    ),
    Release(
        "0.8.0", "2026-07-02", "Hardening & polish",
        (
            ("Fixed", (
                "Background tasks (transcription, imports, AI actions) can no longer crash the app "
                "when they overlap or when you quit mid-task.",
                "Meetings interrupted by a crash or force-quit are now recovered on the next launch "
                "instead of getting stuck on \"Recording\" or \"Transcribing\" forever.",
                "Your settings can no longer be lost to a half-written file; a corrupted config is "
                "kept aside (not silently wiped) so nothing is destroyed.",
                "If a custom recordings folder is on a disconnected drive, recordings fall back to the "
                "default folder instead of losing the meeting.",
                "Home-server transcription no longer hangs forever if the server wedges or Wi-Fi drops, "
                "and the connection test no longer reports success against the wrong service.",
                "A finished recording no longer keeps its identity, so editing attendees for the next "
                "meeting can't overwrite the previous one.",
            )),
            ("Changed", (
                "Security hardening ahead of open-sourcing: meeting content is treated as untrusted "
                "data by the AI (resisting spoken \"prompt injection\"), AI-generated text is rendered "
                "as plain text, and delete/webhook actions are guarded.",
                "UI polish pass: clearer hover / pressed / focus / disabled states throughout, a "
                "distinct green for completed meetings, a call-to-action on the empty home screen, and "
                "tidier sliders, scrollbars and long-title handling.",
            )),
        ),
    ),
    Release(
        "0.7.0", "2026-06-29", "Cleaner speaker attribution",
        (
            ("Changed", (
                "Much better Me/Them separation when recording on speakers. Faint residual bleed of "
                "the other side into your mic was being transcribed and labelled as you; the crosstalk "
                "de-duper now uses time-windowed word containment (robust to run-on segments) and the "
                "mic-vs-system loudness, so the other side's words no longer show up as \"Me\" — while "
                "your own speech is kept even when it echoes theirs. (Headphones still give the cleanest "
                "result.)",
            )),
        ),
    ),
    Release(
        "0.6.0", "2026-06-29", "Faster local transcription",
        (
            ("Added", (
                "Skip-silence (VAD) option for the home Whisper server: it transcribes only speech and "
                "skips silent stretches. Because each channel of a dual-channel recording is silent "
                "while the other side talks, this is a big speed-up. On by default — toggle it in "
                "Settings → Transcription (needs the faster-whisper engine on the server).",
            )),
        ),
    ),
    Release(
        "0.5.0", "2026-06-26", "Recording overlay",
        (
            ("Added", (
                "An always-on-top recording overlay: a small floating bar with a pulsing REC dot, a "
                "live timer, and two lights that glow with your mic and the system audio — so you can "
                "see Earshot is capturing while you're in another app.",
                "Multi-monitor friendly and repositionable — drag it onto any screen and the spot is "
                "remembered (with a Reset position button if it ever ends up off-screen).",
                "Customisable in Settings → General: turn it on/off and set its opacity.",
            )),
        ),
    ),
    Release(
        "0.4.0", "2026-06-26", "Recording safeguards",
        (
            ("Added", (
                "A live warning while recording if a channel goes completely silent — catches a muted "
                "mic or mis-routed system audio before you lose the meeting. It names the affected side "
                "and clears the moment sound is detected.",
            )),
        ),
    ),
    Release(
        "0.3.0", "2026-06-26", "Deepgram transcription",
        (
            ("Added", (
                "Optional Deepgram transcription — a fast, accurate cloud option with no upload-size "
                "limit (great for long meetings). Choose it in Settings → Transcription.",
            )),
        ),
    ),
    Release(
        "0.2.0", "2026-06-26", "Power-user features",
        (
            ("Added", (
                "Home dashboard of pending action items pulled from every past meeting, so nothing "
                "slips through — toggle it on/off in Settings → General.",
                "Custom AI instructions: append your own guidance (tone, perspective, British English, "
                "what to emphasise) to every summary. Off by default — Settings → AI.",
                "Webhook: POST each finished meeting as JSON to your own automation (Slack, Notion, "
                "Zapier, n8n, a CRM…). Choose to fire after transcription or after the AI summary — "
                "Settings → General.",
                "Note templates per meeting type (Sales call, Standup, 1:1…) that steer the AI notes; "
                "pick one on the recording screen. Manage them in Settings → AI.",
                "Full-text search across transcripts, notes, attendees and agendas — not just titles.",
                "Saved AI actions: one-click prompts (e.g. \"Draft a follow-up email\", \"List the "
                "decisions\") you can run on any finished meeting from its page.",
                "Bookmarks: flag key moments while recording with the button or the native B "
                "shortcut (Ctrl+B on Windows, Command+B on Mac), then jump "
                "straight to them from the transcript.",
                "Import existing audio or video files and transcribe + summarise them like a recording.",
                "Talk-time analytics: an approximate \"you vs them\" split shown on each meeting.",
                "This What's-new / changelog view, here in Settings → About.",
            )),
        ),
    ),
    Release(
        "0.1.0", "2026-06-25", "Initial release",
        (
            ("Added", (
                "Dual-channel recording — your mic and the system/meeting audio captured separately, "
                "with echo cancellation.",
                "Transcription via your own home Whisper server or any OpenAI-compatible API.",
                "AI meeting notes with Claude: title, summary, attendees, action items and sections.",
                "Modern PySide6 desktop UI with light and dark themes and a resizable, movable sidebar.",
                "Agenda field and Notion-style notes with checkable action items.",
                "Ask Earshot — ask questions across all your meetings and get answers with citations.",
                "Screen capture — change-detected screenshots saved alongside each meeting.",
                "Clean \"Copy summary\" that pastes rich, markdown-free notes into Notion, email, anywhere.",
                "Settings for default devices, storage folder, auto-transcribe / auto-summary toggles, "
                "and an OpenAI key field.",
                "Packaged Windows installer (Earshot-Setup).",
            )),
        ),
    ),
)


def latest() -> Release:
    return RELEASES[0]


def to_markdown() -> str:
    """Render the release history as Keep-a-Changelog style markdown."""
    out = [
        "# Changelog",
        "",
        "All notable changes to Earshot are documented here.",
        "",
        "The format follows [Keep a Changelog](https://keepachangelog.com/), and the "
        "project aims to follow [Semantic Versioning](https://semver.org/).",
        "",
    ]
    for rel in RELEASES:
        head = f"## [{rel.version}] — {rel.date}"
        if rel.title:
            head += f" · {rel.title}"
        out.append(head)
        out.append("")
        for heading, bullets in rel.sections:
            out.append(f"### {heading}")
            out.append("")
            out.extend(f"- {b}" for b in bullets)
            out.append("")
    return "\n".join(out).rstrip() + "\n"
