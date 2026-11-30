# Streamer Censoring Multitool (SCM)

![SCM Logo](assets/scm_logo.svg)

A local, experimental Windows and OBS streaming safety utility created by
[Intzevidis7](https://github.com/Intzevidis7).

**Streamer Censoring Multitool (SCM)** combines offline **Vosk** speech
recognition, an optional **AI audio keyword model**, **desktop/music audio
monitoring**, **webcam vision guards**, and the **v1.1 Screen / Game Guard**
(`YOLOE` + `NudeNet` + `mss` + OBS WebSocket) to help protect live streams from
accidental profanity, weapons, drugs/substances, and explicit exposure.

When you enable **Enable AI audio keyword model** for the first time, the app
automatically downloads the required XLS-R encoder into:

    models/keyword_v4/pretrained/

The app runs locally on your PC and does not require a cloud transcription
account. Microphone audio, desktop audio, webcam frames, and desktop screen
frames are processed locally, and detections/transcripts appear in the app log.

> Important: This is not a guaranteed content-safety or ban-prevention filter.
> It can miss detections, trigger false beeps or blurs, or react late. Always
> test with a local OBS recording before streaming.

## How the Modules Work Together

SCM can run **Vosk**, the **AI audio keyword model**, **desktop/music
monitoring**, **webcam vision guards**, and **Screen / Game Guard** together:

| System | What it does | When it triggers |
| --- | --- | --- |
| Vosk speech censor | Converts speech to text and matches entries in active Greek, Greeklish, or English word lists | When a listed word is recognized in the delayed mic stream |
| AI audio keyword model | Analyzes 2-second, 16 kHz mono audio windows directly from sound | When a target reaches the configured confidence threshold (default `0.65`) |
| Censor engine | Delays microphone audio and inserts a beep | When either Vosk or the AI audio model detects a target |
| Desktop / music monitor | Monitors desktop loopback audio alongside active stream guards | When desktop/music monitoring is enabled in settings |
| Webcam vision guard (`YOLOE` + `NudeNet`) | Monitors an OBS camera source (or local webcam) for restricted items/smoke and exposure | When a restricted item or exposure class persists past its threshold, blurring/hiding the camera source in OBS |
| Screen / Game Guard (`YOLOE` + `NudeNet` + `mss`) | Captures desktop monitor frames (`mss`) and detects guns/weapons, drugs/substances, and NSFW exposure | When a category persists past its configured duration (`Alert after (s)`), enabling the `Blur` filter on the target OBS source (such as `Display Capture`) and restoring it after clean frames |

If both Vosk and the AI audio model detect the same speech, overlapping audio
is beeped only once.

## Quick Start

### What Users Need

- Windows PC with [OBS Studio](https://obsproject.com/download) (with OBS WebSocket v5 enabled if using OBS blur/restore actions)
- [VB-CABLE](https://vb-audio.com/Cable/), installed separately, if routing processed microphone audio into OBS
- SCM release installer or source/build setup, plus internet access for first-time model downloads and several GB of free disk space

End users do **not** need Python, Inno Setup, source files, or the GitHub
“Source code (zip)” archive when using a release installer.

### Windows SmartScreen Warning

If a release installer is **not code-signed**, Windows may display:

> Windows protected your PC  
> Microsoft Defender SmartScreen prevented an unrecognized app from starting.  
> App: SCM-Setup.exe  
> Publisher: Unknown publisher

This means Windows cannot verify the publisher of the EXE and has not
established reputation for a new download. Only continue if you
intentionally downloaded the file from this project's official GitHub Release
and trust the project. If you choose to continue, click **More info
→ Run anyway** rather than disabling SmartScreen system-wide.

### Speech Recognition Modes

- **Greek only — fastest for Greek streams:** loads the Greek Vosk model and uses `bad_words_el.txt` plus `bad_words_greeklish.txt`.
- **English only — fastest for English streams:** loads the English Vosk model and uses `bad_words_en.txt`.
- **Greek + English — mixed speech, higher CPU use:** loads both recognizers and uses all three language lists.

For Greek-focused streams, use **Greek only** to avoid loading the English
recognizer and reduce memory usage. The language lists are editable
UTF-8 files:

    bad_words_el.txt
    bad_words_en.txt
    bad_words_greeklish.txt

Stop and restart censoring after editing a word list.

## Enable AI Audio Detection

The AI audio keyword model is optional; when disabled, voice censoring uses
only the selected Vosk recognizer(s):

1. Open **Streamer Censoring Multitool (SCM)**.
2. Enable **AI audio keyword model**.
3. Start censoring and wait on the first AI-enabled run while XLS-R downloads into `models/keyword_v4/pretrained/`.

The detector analyzes a 2-second, 16 kHz mono audio window every 0.25 seconds
(automatically resampling 44.1 kHz streams to 16 kHz), using a default
confidence threshold of `0.65`, beeping the most recent 0.45 seconds of audio,
and suppressing repeated detections of the same label for 0.7 seconds.

## Installation & Setup

1. Install [VB-CABLE](https://vb-audio.com/Cable/) (a reboot may be required) and [OBS Studio](https://obsproject.com/download).
2. Install or extract **SCM** and download/place the required Vosk models (`vosk-model-el-gr-0.7` and/or `vosk-model-small-en-us-0.15`) and vision weights (`yoloe-11l-seg.pt`, plus cached prompt embeddings `yoloe_text_pe.pt` / `yoloe_screen_pe.pt` when available).
3. Open **SCM**, select your microphone by full device name, and choose **CABLE Input (VB-Audio Virtual Cable)** as your processed audio output.
4. If using OBS blur/restore for webcam or Screen / Game Guard, enable OBS WebSocket in OBS (**Tools → WebSocket Server Settings**), configure host/port/password in SCM, and verify your target OBS source name (such as `Display Capture`).

## Configure OBS

**Only the microphone is delayed by the audio censor.** SCM does not
automatically delay webcam video, game video, or game audio to match mic delay.

1. Add an **Audio Input Capture** source in OBS set to **CABLE Output (VB-Audio Virtual Cable)**.
2. Mute or remove every raw microphone route (OBS `Settings → Audio → Mic/Aux`, webcam mics, duplicate scene mic sources, or mixer/Sonar routes) so uncensored audio cannot leak into the stream.
3. Keep your webcam or screen/display capture source ready for OBS blur/hide actions triggered by the vision guard or Screen / Game Guard (SCM auto-creates a `Blur` filter if missing).

**Routing summary:** SCM sends processed mic audio to `CABLE Input`; OBS
receives it from `CABLE Output`.

## Test Before Streaming

1. Start SCM and begin monitoring/censoring; wait until status shows active/running.
2. In OBS, click **Start Recording** (not **Start Streaming**).
3. Test normal speech, target list words, optional AI audio triggers, webcam test frames, and screen/game visuals (weapons, drugs/substances, and exposure).
4. Wait longer than your configured delay after speaking before stopping the recording, then inspect the recording and activity log for missed detections, false positives, lag, or raw mic leaks.

## Controls and Logs

| Item | Description |
| --- | --- |
| Delay | Holds microphone audio while recognition runs. |
| Beep volume | Controls beep loudness (for example `0.04` default, `0.02` quieter, or `0` to mute matched words). |
| Word lists | Opens the language-specific lists (`bad_words_el.txt`, `bad_words_en.txt`, `bad_words_greeklish.txt`). |
| Mute unanalyzed audio | Experimental option that may create gaps and is not a fail-safe. |
| AI audio keyword model | Optional helper detector analyzing audio windows alongside Vosk. |
| Screen / Game Guard | Monitors desktop screen (`mss`) for guns/weapons, drugs/substances, and exposure, toggling OBS source blur and restoring once clear. |
| Vision guard & desktop/music monitor | Monitors webcam/OBS source and desktop audio for visual/stream risks. |
| `PARTIAL HEARD` / `HEARD` | Interim and final Vosk speech recognition lines in the log. |
| `BEEP` / `TOO LATE` | Matched censor beep vs. a detection arriving after audio already played. |
| `STATUS: lag ...` | Recognizer backlog indicator; persistent growth means the PC is falling behind. |
| `SCREEN` / `VISION` / `ALERT` | Screen/webcam/OBS guard status, candidate detections, and blur/restore events. |

## Troubleshooting

- **Missing Vosk models:** Verify the downloaded model folders exist under `models/` (such as `am/final.mdl`) and re-run model setup if needed.
- **First-run XLS-R download:** Leave SCM connected to the internet on first AI audio model activation until `models/keyword_v4/pretrained/` finishes downloading.
- **OBS receives no mic audio:** Confirm SCM outputs to `CABLE Input`, OBS captures `CABLE Output`, and you waited past the delay window.
- **Uncensored word leaks through:** Check for an unmuted raw microphone path in OBS or check the log for `TOO LATE`, `PARTIAL`, or recognizer backlog.
- **A/V sync mismatch:** SCM only delays the microphone; adjust source sync/delays separately if needed.
- **False vision triggers or missed detections:** Tune thresholds/persistence in code or test with clean lighting and a local OBS recording before going live.
- **OBS blur toggles off while content is still visible:** Screen / Game Guard samples the unblurred desktop monitor (`mss`) rather than reading back the already-blurred OBS source, keeping the OBS source filter active until the screen is clear.

## Building From Source / Windows Packaging

For maintainers and authorized contributors building on Windows:

1. Set up a Windows Python virtual environment (`.venv`) and install dependencies from `requirements-build.txt`.
2. Ensure `models/`, `yoloe-11l-seg.pt`, cached prompt embeddings (`yoloe_text_pe.pt`, `yoloe_screen_pe.pt`), word lists, `assets/scm_logo.svg`, and `app.ico` are in place as expected by `build_windows.ps1` / PyInstaller / Inno Setup.
3. Test the built app or installer thoroughly with a local OBS recording before publishing a GitHub Release.

Do not commit large model weights, raw webcam frames (`raw_frames/`), build
folders (`build/`, `dist/`, `release/`), or personal `settings.json` files to
the repository.

## Privacy, Credits, and License

- All speech, audio, webcam, and screen processing runs locally on your machine; this project does not intentionally upload audio, recordings, transcripts, webcam frames, or screen captures.
- Created by [Intzevidis7](https://github.com/Intzevidis7).
- See [`LICENSE.md`](LICENSE.md) for custom usage terms and [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) / `licenses/` for third-party licenses.