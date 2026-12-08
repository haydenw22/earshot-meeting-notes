<div align="center">

<img src="docs/logo.svg" width="72" alt="Earshot logo">

# Earshot

**AI meeting notes. No bot in your call.**

A local-first meeting recorder and AI note-taker for Windows and macOS — it records both
sides of any call on your computer, transcribes them, and writes the notes, action
items and answers. Nothing joins your meeting, and no cloud touches your audio
unless you choose one.

[![Latest release](https://img.shields.io/github/v/release/haydenw22/earshot-meeting-notes?label=download&color=6366F1)](https://github.com/haydenw22/earshot-meeting-notes/releases/latest)
[![CI](https://github.com/haydenw22/earshot-meeting-notes/actions/workflows/ci.yml/badge.svg)](https://github.com/haydenw22/earshot-meeting-notes/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/github/license/haydenw22/earshot-meeting-notes?color=22C55E)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20%7C%20macOS%2014.4%2B-0078D6)](https://github.com/haydenw22/earshot-meeting-notes/releases/latest)
[![Website](https://img.shields.io/badge/web-tryearshot.app-A855F7)](https://tryearshot.app)

<img src="docs/screenshots/home_dark.png" width="850" alt="Earshot home — meetings, projects and the to-do rail">

</div>

## Get it

- **Windows:** [download the installer](https://github.com/haydenw22/earshot-meeting-notes/releases/latest/download/EarshotSetup.exe)
  (Windows 10/11, 64-bit). SmartScreen may warn because the installer is new and
  unsigned; it's built from the source in this repo. *More info, then Run anyway.*
- **Mac:** [download the disk image](https://github.com/haydenw22/earshot-meeting-notes/releases/latest/download/Earshot.dmg)
  (Apple Silicon, macOS 14.4 or newer), open it and drag Earshot to Applications.
  The Mac app isn't Apple-signed yet, so macOS blocks the first launch once:
  open *System Settings, Privacy & Security* and click *Open Anyway*. The
  first recording asks for Microphone and System Audio Recording permission.
- A first-run **setup guide** walks you through the choice:
  - **Self-host — free forever.** Bring your own keys (Groq's free tier
    transcribes generously; any Anthropic / OpenAI-compatible / local model
    writes the notes) or point it at your own Whisper server.
  - **[Earshot Plus](https://tryearshot.app/pricing)** — managed transcription
    + AI, zero keys, zero setup. $9/month, 7-day free trial. It's how the
    project pays for itself.

## Why Earshot

Every mainstream meeting-notes tool either sends a **bot** into your call
(awkward, blockable, sometimes against policy) or keeps your **recordings and
transcripts in their cloud** — and several train their own models on your
de-identified data by default. Earshot does neither:

- It records on **two separate channels** right on your PC — your microphone
  ("me") and the system audio ("them"). Works with Zoom, Teams, Meet, Webex, a
  softphone — anything you can hear.
- Speaker attribution is **ground truth**, not diarization guesswork — your
  voice and theirs are physically separate recordings.
- Echo cancellation (WebRTC AEC3, offline) removes *their* voice from *your*
  mic when you're on speakers, without ducking you when you talk over someone.
- Multi-hour meetings are split at quiet moments, transcribed (in parallel on
  cloud providers) and stitched back together automatically.

## What you get

| | |
|---|---|
| <img src="docs/screenshots/detail_light.png" alt="Meeting notes with action-item suggestions and due dates"> | **Notes that end with action.** A tight summary, the decisions, and action-item *suggestions* you approve, edit or dismiss — with due dates filled only when the meeting actually named one. Open items from every meeting roll up into one to-do list. |
| <img src="docs/screenshots/project_light.png" alt="A project page — its meetings in one clean list"> | **Organised the way you work.** Colour-coded projects in a clean sidebar (with an Uncategorized inbox for everything else), one-click filing from any meeting, full-text search, pre-meeting briefs built from your past meetings, and a light/dark theme that follows your taste. |
| <img src="docs/screenshots/integrations_light.png" alt="Integrations — Todoist and webhooks"> | **Plays well with your tools.** Your calendar names each recording and fills in the attendees. Notes post to a Slack channel, become pages in a Notion database, and action items go to Todoist (due dates included). A webhook POSTs finished meetings anywhere Zapier/Make can reach. |

And the rest: **Ask Earshot** natural-language Q&A across every meeting with
citations verified verbatim against the transcripts · call detection that
offers to record when a meeting app starts using your mic · an always-on-top
recording overlay with per-channel level lights · bookmarks while recording ·
talk-time analytics · optional screen-capture context · import of existing
audio/video · crash-safe recording with automatic salvage · a "no input
detected" warning before you waste an hour.

## How it compares

Otter, Fireflies, Fathom and Granola are all capable tools — most now offer
some bot-free capture. What none of them offer is this combination:

| | Earshot | Typical cloud notetaker |
|---|---|---|
| Recordings & transcripts | **Your PC only** | Vendor's cloud (usually US) |
| Open source | **Yes — MIT, this repo** | No |
| Bring your own AI / fully local | **Yes** | No |
| Trains its models on your data | **Never** | Often, by default (opt-out) |
| Price | **Free self-hosted · $9/mo managed** | ~$8–20/user/mo |

Detailed, fact-checked head-to-heads (verified against each vendor's official
pages): [vs Granola](https://tryearshot.app/earshot-vs-granola) ·
[vs Otter](https://tryearshot.app/earshot-vs-otter) ·
[vs Fireflies](https://tryearshot.app/earshot-vs-fireflies) ·
[vs Fathom](https://tryearshot.app/earshot-vs-fathom) ·
[full comparison](https://tryearshot.app/earshot-vs-alternatives). Related
guides: [recording consent laws](https://tryearshot.app/recording-consent-laws)
· [local vs cloud transcription](https://tryearshot.app/local-vs-cloud-meeting-transcription).

## Self-host quickstart (from source)

Requirements: **Python 3.12**, plus either Windows 10/11 or an Apple Silicon Mac
running macOS 14.4 or newer. Mac builds also need the Xcode command-line tools.

Windows:

```sh
py -3.12 -m venv .venv
.venv/Scripts/python -m pip install -r requirements.lock.txt   # pinned, known-good
.venv/Scripts/python main.py
```

macOS:

```sh
python3.12 -m venv .venv-mac
.venv-mac/bin/python -m pip install -r requirements.lock.macos.txt
sh packaging/mac/audiotap/build.sh
.venv-mac/bin/python main.py
```

The setup guide runs on first launch. For transcription, point it at one of:

- your own [`whisper-asr-webservice`](https://github.com/ahmetoner/whisper-asr-webservice)
  container (`ASR_ENGINE=faster_whisper` unlocks VAD skip-silence),
- **Groq** / **OpenAI** / any OpenAI-compatible audio API,
- **Deepgram**.

Notes/Q&A take an Anthropic key, any OpenAI-compatible endpoint, or a fully
local model (Ollama, LM Studio) — on that setup your meetings never leave your
machine.

## Cloud sync (Earshot Plus)

Cloud sync keeps a copy of your meetings on your Earshot account so your team,
and Claude through the Earshot connector, can search them. It is off until you
turn it on in **Settings, Account, Cloud sync**.

- **What is sent:** each meeting's title, date, attendees, agenda, transcript,
  notes, project name, duration, status and template, once the meeting has a
  transcript or notes.
- **What is never sent:** audio, recording folders, bookmarks, public share
  links and Ask Earshot chats.
- **Keep a project private:** right-click it in the sidebar (or use its menu on
  the project page) and choose **Don't sync this project**. Its meetings are
  removed from your account on the next sync, and the project shows a cloud-off
  mark. Meetings in Uncategorized always sync while sync is on.
- **When it runs:** shortly after Earshot opens, a few seconds after you change a
  meeting or project, every ten minutes, and when you press **Sync now**. It runs
  in the background and never holds up recording or transcription.
- **Turning it off** asks whether to also remove the copies on your account.
  Signing out just stops syncing and leaves the copies in place.

## Security & privacy

Read [SECURITY.md](SECURITY.md) for the full policy and threat model. The short
version:

- **Local by default.** Audio, transcripts, notes and the SQLite library live
  under `%LOCALAPPDATA%\Earshot\` on Windows or
  `~/Library/Application Support/Earshot/` on macOS. Nothing leaves your machine except the
  providers **you** configure, the optional webhook and, if you turn it on,
  Cloud sync (text only, never audio).
- **Keys are stored in plaintext** in `config.json` (like most local dev
  tools). Prefer the `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` / `DEEPGRAM_API_KEY`
  environment variables on shared machines.
- **LAN Whisper is plain HTTP** and unauthenticated by default — trusted
  networks only, or put TLS/auth in front.
- AI prompts treat meeting content as untrusted data (spoken "prompt
  injection" is fenced). Ask Earshot answers render as plain text; custom AI
  action results render as Markdown formatting only, with link activation
  disabled.
- **Automatic updates are verified.** The packaged app checks GitHub Releases
  on launch; an installer only runs after it matches the SHA-256 digest
  published with the release, over HTTPS from GitHub.

## Development

Windows:

```sh
# smoke-test the audio hardware (no GUI)
.venv/Scripts/python tools/smoke_record.py 4

# tests — self-contained scripts, no framework needed
.venv/Scripts/python tests/test_core.py
QT_QPA_PLATFORM=offscreen .venv/Scripts/python tests/test_ui_smoke.py
```

CI runs the full suite on every push/PR. One command builds the standalone
app, installs it and creates shortcuts:

```powershell
powershell -ExecutionPolicy Bypass -File "packaging\build_and_install.ps1"
```

Distributable installer: install [Inno Setup](https://jrsoftware.org/isdl.php),
then `iscc packaging\installer.iss`.

macOS test/build commands:

```sh
QT_QPA_PLATFORM=cocoa .venv-mac/bin/python tests/test_ui_smoke.py
.venv-mac/bin/python tests/test_capture_mac.py
sh packaging/mac/audiotap/build.sh
.venv-mac/bin/python -m PyInstaller packaging/earshot_mac.spec --noconfirm --clean
sh packaging/mac/make_dmg.sh
```

The release workflow signs and notarizes the Mac app when Developer ID
credentials are configured, and then verifies the bundle signature, Gatekeeper
acceptance, stapled notarization ticket, architecture, metadata, DMG integrity
and packaged launch. Until those credentials exist, releases ship unsigned
(the `ALLOW_UNSIGNED_MAC_RELEASE` repository variable allows it).

<details>
<summary><b>Project layout</b></summary>

```
meeting_notes/
  config.py, paths.py, changelog.py
  audio/         devices, capture, writer, calibrate, aec
  transcription/ whisper_client, openai_client, deepgram_client, earshot_client, service, merge, chunker
  notes/         schema, anthropic_client, openai_llm, earshot_llm, actions, render, share
  qa/            ask (two-pass Q&A with verified citations)
  integrations/  calendar_feed, slack, notion, todoist, webhook, cloud_sync
  storage/       db, repository (SQLite + FTS5)
  pipeline/      processing
  ui/            shell + pages, onboarding, overlay, theme, workers
main.py          entry point
tools/           smoke_record, screenshots
tests/           self-contained test scripts (no framework needed)
packaging/       PyInstaller spec + Inno Setup script + build_and_install.ps1
```
</details>

## Version history

Every release is documented in [CHANGELOG.md](CHANGELOG.md) — also visible
in-app under **Settings → About**.

## License

[MIT](LICENSE). The desktop app is fully open source; the optional
[Earshot Plus](https://tryearshot.app) backend (managed transcription/AI,
accounts, sync) is the paid, closed service that funds development.

---

<div align="center">

If Earshot is useful to you, a ⭐ helps other people find it.

</div>
