"""NFC Attendance Pro: Flask app, scan pipeline and JSON API."""
from __future__ import annotations

import argparse
import io
import logging
import re
import secrets
import threading
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import openpyxl
from flask import (Flask, Response, abort, flash, jsonify, redirect, render_template, request, send_file,
                   send_from_directory, session, stream_with_context, url_for)
from flask_socketio import SocketIO
from werkzeug.exceptions import HTTPException

import auth
import config
import demo as demo_data
import reports
from camera import Camera, CameraError
from scanner import Scanner
from store import STUDENT_FIELDS, Store, StoreError, norm_uid

log = logging.getLogger("nfc")
PHOTO_RE = re.compile(r"[\w.\-]+\.(jpg|png)", re.I)
REPORT_RE = re.compile(r"[\w.\-]+\.(pdf|xlsx)", re.I)
IMPORT_HEADERS = {"name": "name", "enrollment no": "enrollment_no", "roll no": "roll_no",
                  "section": "section", "subject": "subject", "nfc uid": "nfc_uid"}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def ok(status: int = 200, **data):
    return jsonify(ok=True, **data), status


def fail(message: str, status: int = 400):
    return jsonify(ok=False, error=message), status


def public_student(s: dict) -> dict:
    return {**s, "active": bool(s["active"])}


def pick(row: dict, keys: tuple) -> dict:
    return {k: row[k] for k in keys}


def slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "", text)


class Pipeline:
    """The only place that wires scanner, store, camera and Socket.IO together."""

    def __init__(self, store: Store, scanner: Scanner, camera: Camera, socketio: SocketIO):
        self.store, self.scanner, self.camera, self.socketio = store, scanner, camera, socketio
        self.scanning = False
        self.last_scan: dict | None = None

    def emit(self, event: str, payload: dict) -> None:
        self.socketio.emit(event, payload)

    def begin(self) -> None:
        self.last_scan = None
        self.scanning = True
        self.scanner.start(self.handle_uid, lambda status: self.emit("reader_status", status))

    def finish(self) -> None:
        self.scanning = False
        self.scanner.stop()
        self.camera.release()

    def handle_uid(self, raw_uid: str) -> None:
        try:
            self._handle(norm_uid(raw_uid))
        except Exception:
            log.exception("Scan handling failed")
            self.emit("scan_result", {"result": "error", "message": "Scan failed unexpectedly; see the server log",
                                      "uid": norm_uid(raw_uid), "student": None, "time": datetime.now().strftime("%H:%M:%S"),
                                      "photo_url": None, "photo_error": None, "stats": None})

    def _handle(self, uid: str) -> None:
        session_row = self.store.active_session()
        if not session_row:
            return
        known = self.store.student_by_uid(uid)
        self.emit("scan_detected", {"uid": uid, "student": {"name": known["name"], "roll_no": known["roll_no"]} if known else None})
        outcome = self.store.record_scan(session_row["session_id"], uid)
        if not outcome:
            return
        result, student, record = outcome["result"], outcome["student"], outcome["record"]
        photo_url = photo_error = None
        if result == "recorded":
            self.emit("scan_status", {"stage": "capturing"})
            try:
                filename = self.camera.capture(student["student_id"])
                self.store.set_photo(record["record_id"], filename)
                photo_url = f"/photos/{filename}"
            except CameraError as e:
                photo_error = str(e)
            except Exception:
                log.exception("Photo capture failed")
                photo_error = "Photo capture failed"
        messages = {
            "recorded": f"{student['name']} marked present" if student else "",
            "duplicate": f"{student['name']} is already marked present" if student else "",
            "unregistered": "This card is not registered to any student",
            "wrong_section": f"{student['name']} is in section {student['section']}, not {session_row['section']}" if student else "",
        }
        _, _, stats = self.store.roster(session_row["session_id"])
        payload = {"result": result, "message": messages[result], "uid": uid,
                   "student": pick(student, ("student_id", "name", "roll_no", "enrollment_no", "section")) if student else None,
                   "time": record["time"] if record else datetime.now().strftime("%H:%M:%S"),
                   "photo_url": photo_url or (f"/photos/{record['photo']}" if record and record["photo"] else None),
                   "photo_error": photo_error, "stats": stats}
        self.last_scan = payload
        self.emit("scan_result", payload)


def create_app(data_dir: str | Path | None = None, demo: bool | None = None) -> Flask:
    cfg = config.load(data_dir, demo)
    app = Flask(__name__)
    app.config.update(SECRET_KEY=cfg.secret_key, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                      PERMANENT_SESSION_LIFETIME=timedelta(hours=8), MAX_CONTENT_LENGTH=2 * 1024 * 1024)
    socketio = SocketIO(app, async_mode="threading")

    store = Store(cfg.data_dir)
    default_data = cfg.data_dir == config.BASE_DIR / "data"
    store.migrate_legacy(config.BASE_DIR / "static" if default_data and not cfg.demo else None)
    if cfg.demo:
        demo_data.seed(store)
    elif not store.list_admins():
        if cfg.admin_username and cfg.admin_password:
            store.add_admin(cfg.admin_username, cfg.admin_password)
        else:
            log.warning("No admin account exists, so login is disabled. Create one with: "
                        "ADMIN_USERNAME=<name> ADMIN_PASSWORD=<password> python app.py")
    if not cfg.demo and (weak := auth.default_password_users(store)):
        log.warning("Admin account(s) %s use a known default password. Change it.", ", ".join(weak))

    pipe = Pipeline(store, Scanner(demo=cfg.demo), Camera(store.photos, demo=cfg.demo, index=cfg.camera_index), socketio)
    throttle = auth.Throttle()
    app.extensions["services"] = SimpleNamespace(cfg=cfg, store=store, pipeline=pipe, throttle=throttle)
    read_lock = threading.Lock()
    if store.active_session():
        pipe.begin()

    # ---- cross-cutting ----------------------------------------------------
    @app.context_processor
    def inject_context():
        return {"user": session.get("user"), "demo": cfg.demo, "csrf_token": auth.csrf_token(),
                "active_session": store.active_session() if "user" in session else None}

    @app.before_request
    def csrf_guard():
        if request.method in ("GET", "HEAD", "OPTIONS") or auth.csrf_ok() or ("user" not in session and request.path != "/login"):
            return None
        if request.path == "/login":
            flash("Your page expired. Please try again.")
            return redirect(url_for("login"))
        return fail("Invalid or missing CSRF token", 403)

    app.after_request(auth.add_security_headers)

    @app.errorhandler(StoreError)
    def on_store_error(e: StoreError):
        return fail(str(e), e.status)

    @app.errorhandler(Exception)
    def on_error(e: Exception):
        if isinstance(e, HTTPException):
            message = "File too large (2 MB maximum)" if e.code == 413 else e.description
            return fail(message, e.code) if request.path.startswith(auth.NON_PAGE_PREFIXES) else e
        log.exception("Unhandled error on %s", request.path)
        return fail("Internal server error", 500)

    @socketio.on("connect")
    def on_connect(_auth=None):
        return "user" in session

    # ---- auth pages -------------------------------------------------------
    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "GET":
            if "user" in session:
                return redirect(auth.safe_next(request.args.get("next")))
            return render_template("login.html")
        username, password = request.form.get("username", "")[:64], request.form.get("password", "")[:256]
        key = f"{request.remote_addr}|{username.strip().casefold()}"
        if throttle.blocked(key):
            return render_template("login.html", error="Too many failed attempts. Wait a few minutes and try again."), 429
        if not store.list_admins():
            return render_template("login.html", error="No admin account is set up. See the server log for instructions."), 503
        name = auth.verify_login(store, username, password)
        if not name:
            throttle.fail(key)
            log.warning("Failed login for %r from %s", username[:64], request.remote_addr)
            return render_template("login.html", error="Incorrect username or password."), 401
        throttle.reset(key)
        session.clear()
        session.permanent = True
        session["user"] = name
        log.info("Login: %s", name)
        return redirect(auth.safe_next(request.args.get("next")))

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    # ---- pages ------------------------------------------------------------
    for rule, endpoint, template in (("/", "dashboard", "index.html"), ("/students", "students_page", "students.html"),
                                     ("/history", "history", "history.html"), ("/reports", "reports_page", "reports.html")):
        app.add_url_rule(rule, endpoint, auth.login_required(lambda template=template: render_template(template)))

    @app.get("/session/new")
    @auth.login_required
    def session_new():
        return redirect(url_for("session_live")) if store.active_session() else render_template("session_new.html")

    @app.get("/session/live")
    @auth.login_required
    def session_live():
        return render_template("session_live.html") if store.active_session() else redirect(url_for("session_new"))

    @app.get("/students/new")
    @auth.login_required
    def student_new():
        return render_template("student_new.html", prefill_uid=norm_uid(request.args.get("uid")))

    @app.get("/history/<session_id>")
    @auth.login_required
    def history_detail(session_id: str):
        if not store.get_session(session_id):
            abort(404)
        return render_template("history_detail.html", session_id=session_id)

    # ---- status / dashboard -----------------------------------------------
    @app.get("/api/status")
    @auth.login_required
    def api_status():
        return ok(reader=pipe.scanner.status(), camera=pipe.camera.status(), demo=cfg.demo, active_session=store.active_session())

    @app.get("/api/dashboard")
    @auth.login_required
    def api_dashboard():
        return ok(students_total=len(store.list_students()), sections=store.sections(), active_session=store.active_session(),
                  recent_sessions=[pick(s, ("session_id", "subject", "section", "started_at", "status", "stats"))
                                   for s in store.list_sessions()[:5]], today=store.today_counts())

    @app.get("/api/sections")
    @auth.login_required
    def api_sections():
        return ok(sections=store.sections())

    # ---- students ---------------------------------------------------------
    def body() -> dict:
        data = request.get_json(silent=True)
        return data if isinstance(data, dict) else {}

    def student_fields() -> dict:
        return {k: v for k, v in body().items() if k in STUDENT_FIELDS}

    @app.get("/api/students")
    @auth.login_required
    def api_students():
        rows = store.list_students(request.args.get("section", ""), request.args.get("q", ""),
                                   request.args.get("include_inactive") == "1")
        return ok(students=[public_student(s) for s in rows])

    @app.post("/api/students")
    @auth.login_required
    def api_student_create():
        return ok(201, student=public_student(store.add_student(**student_fields())))

    @app.put("/api/students/<student_id>")
    @auth.login_required
    def api_student_update(student_id: str):
        return ok(student=public_student(store.update_student(student_id, **student_fields())))

    @app.delete("/api/students/<student_id>")
    @auth.login_required
    def api_student_archive(student_id: str):
        store.set_student_active(student_id, False)
        return ok()

    @app.post("/api/students/<student_id>/restore")
    @auth.login_required
    def api_student_restore(student_id: str):
        store.set_student_active(student_id, True)
        return ok()

    @app.post("/api/students/scan-uid")
    @auth.login_required
    def api_scan_uid():
        if pipe.scanning:
            return fail("End the session first", 409)
        if cfg.demo:
            taken = {s["nfc_uid"] for s in store.list_students(include_inactive=True)}
            uid = secrets.token_hex(4).upper()
            while uid in taken:
                uid = secrets.token_hex(4).upper()
        elif not read_lock.acquire(blocking=False):
            return fail("Another card read is in progress", 409)
        else:
            try:
                uid = norm_uid(pipe.scanner.read_once(10.0))
            except RuntimeError:
                return fail("End the session first", 409)
            finally:
                read_lock.release()
        if not uid:
            return fail("No card detected", 408)
        if owner := store.student_by_uid(uid, include_inactive=True):
            return fail(f"This card is already assigned to {owner['student_id']} ({owner['name']})", 409)
        return ok(uid=uid)

    @app.post("/api/students/import")
    @auth.login_required
    def api_students_import():
        upload = request.files.get("file")
        if not upload or not upload.filename.lower().endswith(".xlsx"):
            return fail("Upload an .xlsx file", 422)
        try:
            wb = openpyxl.load_workbook(upload.stream, read_only=True, data_only=True)
            rows = wb.active.iter_rows(values_only=True)
            header = [IMPORT_HEADERS.get(str(h or "").strip().lower()) for h in next(rows, ())]
            records = [(n, {k: v for k, v in zip(header, r) if k})
                       for n, r in enumerate(rows, start=2) if any(c not in (None, "") for c in r)]
            wb.close()
        except Exception:
            return fail("Could not read that Excel file", 422)
        if not {"name", "section", "nfc_uid"} <= set(header):
            return fail("Columns required: Name, Section, NFC UID", 422)
        return ok(**store.import_students(records[:5000]))

    @app.get("/api/students/export.xlsx")
    @auth.login_required
    def api_students_export():
        data = reports.students_xlsx(store.list_students())
        return send_file(io.BytesIO(data), mimetype=XLSX, as_attachment=True, download_name="students.xlsx")

    # ---- live session -----------------------------------------------------
    def make_pdf(session_id: str) -> dict:
        row, roster, stats = store.roster(session_id)
        filename = f"attendance_{slug(row['section']) or 'session'}_{session_id}.pdf"
        target = store.reports / filename
        try:
            reports.build_pdf(target, row, roster, stats, store.photos)
        except Exception:
            target.unlink(missing_ok=True)
            raise
        return {"filename": filename, "url": f"/reports/files/{filename}"}

    def broadcast_roster(session_id: str) -> tuple[list[dict], dict]:
        _, roster, stats = store.roster(session_id)
        pipe.emit("roster_changed", {"stats": stats})
        return roster, stats

    def require_active() -> dict:
        row = store.active_session()
        if not row:
            raise StoreError("No active session", 404)
        return row

    @app.post("/api/sessions")
    @auth.login_required
    def api_session_start():
        data = body()
        row = store.start_session(data.get("subject", ""), data.get("section", ""), data.get("class_start", ""),
                                  data.get("class_end", ""), session["user"])
        pipe.begin()
        return ok(201, session=row)

    @app.get("/api/sessions/active")
    @auth.login_required
    def api_session_active():
        row = require_active()
        _, roster, stats = store.roster(row["session_id"])
        return ok(session=row, stats=stats, roster=roster, last_scan=pipe.last_scan)

    @app.post("/api/sessions/active/attendance")
    @auth.login_required
    def api_manual_mark():
        row, student_id = require_active(), str(body().get("student_id", ""))
        store.mark_manual(row["session_id"], student_id)
        roster, stats = broadcast_roster(row["session_id"])
        return ok(roster_item=next(r for r in roster if r["student_id"] == student_id), stats=stats)

    @app.delete("/api/sessions/active/attendance/<student_id>")
    @auth.login_required
    def api_manual_unmark(student_id: str):
        row = require_active()
        store.void(row["session_id"], student_id)
        return ok(stats=broadcast_roster(row["session_id"])[1])

    @app.post("/api/sessions/active/reset")
    @auth.login_required
    def api_session_reset():
        row = require_active()
        store.void(row["session_id"])
        pipe.last_scan = None
        return ok(stats=broadcast_roster(row["session_id"])[1])

    @app.post("/api/sessions/active/end")
    @auth.login_required
    def api_session_end():
        row = store.end_session(require_active()["session_id"])
        pipe.finish()
        report, report_error = None, None
        try:
            report = make_pdf(row["session_id"])
        except Exception as e:
            log.exception("PDF report failed")
            report_error = f"Attendance was saved, but the PDF could not be created: {e}"
        _, _, stats = store.roster(row["session_id"])
        return ok(stats=stats, report=report, report_error=report_error)

    # ---- history ----------------------------------------------------------
    @app.get("/api/sessions")
    @auth.login_required
    def api_sessions():
        rows = store.list_sessions(request.args.get("section", ""), request.args.get("from", ""),
                                   request.args.get("to", ""), request.args.get("q", ""))
        keys = ("session_id", "subject", "section", "started_at", "ended_at", "status", "stats")
        return ok(sessions=[pick(s, keys) for s in rows])

    @app.get("/api/sessions/<session_id>")
    @auth.login_required
    def api_session_detail(session_id: str):
        row, roster, stats = store.roster(session_id)
        return ok(session=row, stats=stats, roster=roster)

    @app.get("/api/sessions/<session_id>/export.xlsx")
    @auth.login_required
    def api_session_export(session_id: str):
        row, roster, _ = store.roster(session_id)
        name = f"attendance_{slug(row['section'])}_{session_id}.xlsx"
        return send_file(io.BytesIO(reports.session_xlsx(row, roster)), mimetype=XLSX, as_attachment=True, download_name=name)

    @app.post("/api/sessions/<session_id>/report")
    @auth.login_required
    def api_session_report(session_id: str):
        if not store.get_session(session_id):
            return fail("Session not found", 404)
        return ok(report=make_pdf(session_id))

    # ---- reports and photos ----------------------------------------------
    @app.get("/api/reports")
    @auth.login_required
    def api_reports():
        files = [f for f in store.reports.iterdir() if f.is_file() and REPORT_RE.fullmatch(f.name)]
        files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
        return ok(reports=[{"filename": f.name, "type": "PDF" if f.suffix.lower() == ".pdf" else "Excel",
                            "size": f.stat().st_size, "modified": datetime.fromtimestamp(f.stat().st_mtime).isoformat(timespec="seconds"),
                            "url": f"/reports/files/{f.name}"} for f in files])

    @app.get("/reports/files/<filename>")
    @auth.login_required
    def report_file(filename: str):
        if not REPORT_RE.fullmatch(filename):
            abort(404)
        return send_from_directory(store.reports, filename, as_attachment=request.args.get("download") == "1")

    @app.delete("/api/reports/<filename>")
    @auth.login_required
    def api_report_delete(filename: str):
        path = store.reports / filename
        if not REPORT_RE.fullmatch(filename) or not path.is_file():
            return fail("Report not found", 404)
        path.unlink()
        return ok()

    @app.get("/photos/<filename>")
    @auth.login_required
    def photo(filename: str):
        if not PHOTO_RE.fullmatch(filename):
            abort(404)
        resp = send_from_directory(store.photos, filename)
        resp.cache_control.private, resp.cache_control.max_age = True, 3600
        return resp

    # ---- camera and demo --------------------------------------------------
    @app.get("/camera/stream")
    @auth.login_required
    def camera_stream():
        def frames():
            for jpeg in pipe.camera.frames():
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
        return Response(stream_with_context(frames()), mimetype="multipart/x-mixed-replace; boundary=frame",
                        headers={"Cache-Control": "no-store"})

    @app.get("/api/demo/cards")
    @auth.login_required
    def api_demo_cards():
        if not cfg.demo:
            abort(404)
        active = store.active_session()
        return ok(cards=demo_data.cards(store, active["section"] if active else None))

    @app.post("/api/demo/scan")
    @auth.login_required
    def api_demo_scan():
        if not cfg.demo:
            abort(404)
        require_active()
        pipe.scanner.inject(str(body().get("uid", "")))
        return ok()

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="NFC Attendance Pro")
    parser.add_argument("--demo", action="store_true", help="synthetic data, simulated reader and camera")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = create_app(demo=True if args.demo else None)
    cfg = app.extensions["services"].cfg
    if cfg.host not in ("127.0.0.1", "localhost", "::1"):
        log.warning("Listening on %s without TLS; put it behind HTTPS if it leaves a trusted network.", cfg.host)
    log.info("Serving on http://%s:%s%s", cfg.host, cfg.port, " (demo mode)" if cfg.demo else "")
    app.extensions["socketio"].run(app, host=cfg.host, port=cfg.port, debug=cfg.debug, use_reloader=False,
                                   allow_unsafe_werkzeug=True)


if __name__ == "__main__":
    main()
