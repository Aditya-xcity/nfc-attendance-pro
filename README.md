# NFC Attendance Pro

A classroom attendance station. Students tap an NFC card on a PC/SC reader, the system records attendance for the active class session, captures a webcam photo at the moment of the tap, and produces per-session PDF and Excel reports.

The webcam photo is stored as a visual record for the teacher. The system does **not** perform face recognition.

[![Tap & Track - Project Demonstration](https://img.youtube.com/vi/HwwL5GMq1LI/maxresdefault.jpg)](https://youtu.be/HwwL5GMq1LI)

## Screenshots

Captured in demo mode with synthetic students and a placeholder camera.

![Dashboard](docs/screenshots/dashboard.png)

![Live attendance session](docs/screenshots/live-session.png)

| Students | History |
|---|---|
| ![Students](docs/screenshots/students.png) | ![History](docs/screenshots/history.png) |

The live session on a phone-sized screen:

<img src="docs/screenshots/live-session-mobile.png" alt="Live session on mobile" width="300">

## Features

- Class sessions by subject and section, with a live roster (present/absent, search, filters, attendance percentage)
- NFC card scanning with clear states: waiting, card detected, capturing photo, recorded, duplicate, unregistered card, wrong section, reader disconnected, capture failure
- Manual mark/undo by the teacher; reset and end-session actions ask for confirmation
- Attendance history is never deleted: reset and undo mark records as voided
- Student registration (including scanning a card), editing, archiving, Excel import/export
- PDF report per session and Excel export
- Demo mode with synthetic students, simulated scans and a placeholder camera, so the whole app runs without hardware

## Technology

Python 3.10+, Flask, Flask-SocketIO (long-polling transport), openpyxl (Excel storage), reportlab (PDF), pyscard (PC/SC reader, optional), OpenCV (webcam, optional). Plain HTML/CSS/JS on the front end, no build step.

## Hardware

- A PC/SC-compatible contactless (NFC) reader and NFC cards
- A webcam (optional; attendance still works without one, photos are skipped)

Tested only on Windows 10 with the laptop's built-in contactless reader being detected and a webcam capturing a frame. **A real card read has not been verified in this rebuild**; the reader code reuses the original approach (APDU `FF CA 00 00 00`). macOS, Linux and external USB readers are untested.

## Installation

```bash
git clone https://github.com/Aditya-xcity/nfc-attendance-pro.git
cd nfc-attendance-pro
python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt
```

`pyscard` and `opencv-python` are optional. If they are missing or fail to install, the app still starts and shows the reader/camera as unavailable, and demo mode works without them.

### Platform notes for the reader and camera

| | Reader | Camera |
|---|---|---|
| Windows | The Smart Card service (`SCardSvr`) must be running; most readers install a driver automatically. `pip install pyscard` uses a prebuilt wheel. | Allow desktop apps to use the camera (Settings > Privacy > Camera). Close Teams/Zoom/browser tabs using it. |
| macOS | PC/SC is built in; most USB CCID readers need no driver. | The first capture asks permission for the app that launched Python (Terminal, VS Code). If denied, enable it in System Settings > Privacy & Security > Camera. |
| Linux | `sudo apt install pcscd pcsc-tools libpcsclite-dev swig build-essential python3-dev`, then `sudo systemctl enable --now pcscd`. Verify with `pcsc_scan`. Some readers are claimed by the kernel `pn533` module and need it blacklisted. | Add your user to the `video` group and log in again. Set `CAMERA_INDEX` if it is not `/dev/video0`. |

## Configuration

Copy `.env.example` to `.env` (optional; every value has a default).

| Variable | Default | Purpose |
|---|---|---|
| `DATA_DIR` | `./data` | Workbooks, photos, reports, generated secret key |
| `HOST` / `PORT` | `127.0.0.1` / `5000` | Bind address. Keep the default unless you need LAN access. |
| `SECRET_KEY` | generated | Flask session key; generated once and stored in `DATA_DIR/.secret_key` |
| `CAMERA_INDEX` | `0` | Webcam device |
| `NFC_DEMO` | `0` | `1` enables demo mode |
| `FLASK_DEBUG` | `0` | Debug mode is off unless set |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD` | unset | Creates the first administrator if none exists |

There are no default credentials. Without an administrator, login is disabled and the console explains how to create one.

## Running

Normal mode, first run (creates the administrator):

```bash
# macOS/Linux
ADMIN_USERNAME=teacher ADMIN_PASSWORD='choose-a-strong-password' python app.py
# Windows PowerShell
$env:ADMIN_USERNAME="teacher"; $env:ADMIN_PASSWORD="choose-a-strong-password"; python app.py
```

Later runs: `python app.py`, then open http://127.0.0.1:5000.

Existing data from the previous version is migrated automatically on first start (originals are copied to `DATA_DIR/backup-<timestamp>/`). Plaintext admin passwords are converted to hashes; NFC-card administrator login was removed because a card UID can be cloned. Change any old default password (`admin123`, `hod123`, `class123`); the app warns if one is still in use.

## Demo mode

```bash
python app.py --demo          # or NFC_DEMO=1 python app.py
```

Open http://127.0.0.1:5000 and sign in with `demo` / `demo-pass`. Demo mode stores data in `DATA_DIR/demo`, separate from real data. It seeds synthetic students (`DEMO-A`, `DEMO-B`), provides a "Simulate scan" panel on the live page, and uses a generated placeholder instead of a camera. Simulated scans go through the same server pipeline as real ones, but no hardware is involved.

## Tests

```bash
pip install pytest
python -m pytest tests
```

The suite uses synthetic data and the demo scanner/camera. It does not test physical hardware.

## Known limitations

- Physical card reads, macOS, Linux and USB readers are untested (see Hardware).
- Excel files are re-read on every operation and suit a class or department, not a whole university.
- An ended session's roster is computed from the current students of that section, so students added later appear as absent in old sessions.
- PDF reports use a Latin-only font; names in other scripts will not render.
- Live updates use long-polling (no `simple-websocket` dependency).
- Run it on a trusted machine. The default bind address is local-only; if you expose it on a network, put it behind HTTPS.

## License

MIT. See `LICENSE`.
