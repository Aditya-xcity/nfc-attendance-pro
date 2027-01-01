"""Excel-backed data store: one process-wide lock, atomic saves, rows are voided or archived, never deleted."""
from __future__ import annotations

import logging
import os
import re
import shutil
import tempfile
import threading
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterable

import openpyxl
from werkzeug.security import generate_password_hash

log = logging.getLogger(__name__)
_LOCK = threading.RLock()

TABLES = {
    "students": [("student_id", "Student ID"), ("name", "Name"), ("enrollment_no", "Enrollment No"),
                 ("roll_no", "Roll No"), ("section", "Section"), ("subject", "Subject"),
                 ("nfc_uid", "NFC UID"), ("active", "Active")],
    "sessions": [("session_id", "Session ID"), ("subject", "Subject"), ("section", "Section"),
                 ("class_start", "Class Start"), ("class_end", "Class End"), ("started_at", "Started At"),
                 ("ended_at", "Ended At"), ("status", "Status"), ("started_by", "Started By")],
    "attendance": [("record_id", "Record ID"), ("session_id", "Session ID"), ("student_id", "Student ID"),
                   ("date", "Date"), ("time", "Time"), ("timestamp", "Timestamp"), ("method", "Method"),
                   ("photo", "Photo"), ("status", "Status"), ("legacy_uid", "Legacy UID")],
    "admins": [("username", "Username"), ("password_hash", "Password Hash")],
}
STUDENT_FIELDS = ("name", "enrollment_no", "roll_no", "section", "subject", "nfc_uid")
LIMITS = {"name": 100, "enrollment_no": 40, "roll_no": 20, "section": 30, "subject": 80}
_TIME = re.compile(r"^\d{2}:\d{2}$")


class StoreError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _clean(value, limit: int = 200) -> str:
    return re.sub(r"[\x00-\x1f\x7f]", " ", str(value if value is not None else "")).strip()[:limit]


def norm_uid(raw) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", str(raw or "")).upper()


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _find(rows: list[dict], **match) -> dict | None:
    return next((r for r in rows if all(r[k] == v for k, v in match.items())), None)


def _same_section(a: str, b: str) -> bool:
    return a.upper() == b.upper()


def stats_of(roster: list[dict]) -> dict:
    present = sum(1 for r in roster if r["status"] == "present")
    total = len(roster)
    return {"total": total, "present": present, "absent": total - present,
            "percent": round(present * 100 / total, 1) if total else 0.0}


def _roll_key(item: dict):
    roll = item["roll_no"]
    return (0, int(roll), item["name"]) if roll.isdigit() else (1, 0, item["name"] + roll)


class Store:
    def __init__(self, data_dir: Path):
        self.dir = Path(data_dir)
        self.photos = self.dir / "photos"
        self.reports = self.dir / "reports"
        for d in (self.dir, self.photos, self.reports):
            d.mkdir(parents=True, exist_ok=True)

    # ---- file layer -------------------------------------------------------
    def _path(self, table: str) -> Path:
        return self.dir / f"{table}.xlsx"

    @staticmethod
    def _sheet(path: Path) -> tuple[list[str], list[dict]]:
        """Header and rows keyed by header text; empty when the file is absent."""
        if not path.exists():
            return [], []
        try:
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        except PermissionError:
            raise StoreError(f"{path.name} is locked by another program; close it and retry", 503)
        try:
            it = wb.active.iter_rows(values_only=True)
            header = [_cell(h) for h in next(it, ())]
            rows = [dict(zip(header, map(_cell, r))) for r in it if any(c not in (None, "") for c in r)]
        finally:
            wb.close()
        return header, rows

    def _read(self, table: str) -> list[dict]:
        cols = TABLES[table]
        _, raw = self._sheet(self._path(table))
        rows = [{key: r.get(head, "") for key, head in cols} for r in raw]
        if table == "students":
            for r in rows:
                r["active"] = 0 if r["active"] in ("0", "0.0") else 1
        return rows

    def _write(self, table: str, rows: list[dict]) -> None:
        self._atomic_save(self._path(table), [h for _, h in TABLES[table]],
                          [[r.get(k, "") for k, _ in TABLES[table]] for r in rows])

    @staticmethod
    def _atomic_save(path: Path, header: list[str], rows: list[list]) -> None:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = path.stem.title()
        ws.append(header)
        for row in rows:
            ws.append(row)
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str):
                    c.data_type = "s"  # keep "=..." text as text, never a formula
        fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        os.close(fd)
        try:
            wb.save(tmp)
            os.replace(tmp, path)
        except PermissionError:
            raise StoreError(f"{path.name} is locked by another program; close it and retry", 503)
        finally:
            Path(tmp).unlink(missing_ok=True)

    @staticmethod
    def _now() -> datetime:
        return datetime.now()

    # ---- students ---------------------------------------------------------
    def list_students(self, section: str = "", q: str = "", include_inactive: bool = False) -> list[dict]:
        with _LOCK:
            rows = self._read("students")
        section, q = section.strip().upper(), q.strip().casefold()
        out = [s for s in rows
               if (include_inactive or s["active"])
               and (not section or s["section"].upper() == section)
               and (not q or q in " ".join((s["name"], s["enrollment_no"], s["roll_no"], s["nfc_uid"], s["student_id"])).casefold())]
        return sorted(out, key=lambda s: (s["section"], _roll_key(s)))

    def student_by_uid(self, uid: str, include_inactive: bool = False) -> dict | None:
        return _find(self.list_students(include_inactive=include_inactive), nfc_uid=uid)

    def sections(self) -> list[str]:
        return sorted({s["section"] for s in self.list_students() if s["section"]})

    @staticmethod
    def _validate_student(data: dict, others: list[dict]) -> dict:
        s = {k: _clean(data.get(k, ""), LIMITS.get(k, 64)) for k in STUDENT_FIELDS}
        s["section"] = s["section"].upper()
        s["subject"] = s["subject"] or "General"
        s["nfc_uid"] = norm_uid(s["nfc_uid"])
        for field, label in (("name", "Name"), ("section", "Section"), ("nfc_uid", "NFC UID")):
            if not s[field]:
                raise StoreError(f"{label} is required", 422)
        if not 4 <= len(s["nfc_uid"]) <= 32:
            raise StoreError("NFC UID must be 4-32 letters or digits", 422)
        for o in others:
            if o["nfc_uid"] == s["nfc_uid"]:
                raise StoreError(f"NFC UID {s['nfc_uid']} is already assigned to {o['student_id']} ({o['name']})", 409)
            if s["enrollment_no"] and o["enrollment_no"].casefold() == s["enrollment_no"].casefold():
                raise StoreError(f"Enrollment No {s['enrollment_no']} already exists for {o['student_id']} ({o['name']})", 409)
        return s

    @staticmethod
    def _next_id(rows: list[dict], key: str, prefix: str, width: int) -> str:
        nums = [int(r[key][len(prefix):]) for r in rows if r[key].startswith(prefix) and r[key][len(prefix):].isdigit()]
        return f"{prefix}{max(nums, default=0) + 1:0{width}d}"

    def add_student(self, **fields) -> dict:
        with _LOCK:
            rows = self._read("students")
            student = self._validate_student(fields, rows)
            student.update(student_id=self._next_id(rows, "student_id", "S", 4), active=1)
            self._write("students", rows + [student])
        return student

    def update_student(self, student_id: str, **fields) -> dict:
        with _LOCK:
            rows = self._read("students")
            current = _find(rows, student_id=student_id)
            if not current:
                raise StoreError("Student not found", 404)
            merged = {**current, **{k: v for k, v in fields.items() if k in STUDENT_FIELDS}}
            current.update(self._validate_student(merged, [s for s in rows if s is not current]))
            self._write("students", rows)
        return current

    def set_student_active(self, student_id: str, active: bool) -> None:
        with _LOCK:
            rows = self._read("students")
            student = _find(rows, student_id=student_id)
            if not student:
                raise StoreError("Student not found", 404)
            student["active"] = int(active)
            self._write("students", rows)

    def import_students(self, records: Iterable[tuple[int, dict]]) -> dict:
        """records are (sheet row number, fields) pairs."""
        added, errors = 0, []
        with _LOCK:
            rows = self._read("students")
            for n, rec in records:
                try:
                    s = self._validate_student(rec, rows)
                except StoreError as e:
                    errors.append({"row": n, "error": str(e)})
                    continue
                s.update(student_id=self._next_id(rows, "student_id", "S", 4), active=1)
                rows.append(s)
                added += 1
            if added:
                self._write("students", rows)
        return {"added": added, "skipped": len(errors), "errors": errors}

    # ---- admins -----------------------------------------------------------
    def list_admins(self) -> list[dict]:
        with _LOCK:
            return self._read("admins")

    def add_admin(self, username: str, password: str) -> None:
        username = _clean(username, 64)
        if not username or not password:
            raise StoreError("Username and password are required", 422)
        with _LOCK:
            rows = self._read("admins")
            if any(a["username"].casefold() == username.casefold() for a in rows):
                raise StoreError("Admin already exists", 409)
            self._write("admins", rows + [{"username": username, "password_hash": generate_password_hash(password)}])

    # ---- sessions ---------------------------------------------------------
    def active_session(self) -> dict | None:
        with _LOCK:
            return _find(self._read("sessions"), status="active")

    def get_session(self, session_id: str) -> dict | None:
        with _LOCK:
            return _find(self._read("sessions"), session_id=session_id)

    def start_session(self, subject: str, section: str, class_start: str, class_end: str, started_by: str) -> dict:
        section, subject = _clean(section, 30).upper(), _clean(subject, 80) or "General"
        class_start, class_end = _clean(class_start, 5), _clean(class_end, 5)
        if not section:
            raise StoreError("Section is required", 422)
        if any(t and not _TIME.match(t) for t in (class_start, class_end)):
            raise StoreError("Class times must look like HH:MM", 422)
        with _LOCK:
            sessions = self._read("sessions")
            if any(s["status"] == "active" for s in sessions):
                raise StoreError("A session is already active", 409)
            if not self.list_students(section=section):
                raise StoreError(f"Section {section} has no active students", 422)
            now = self._now()
            sid, ids = now.strftime("%Y%m%d-%H%M%S"), {s["session_id"] for s in sessions}
            while sid in ids:
                now += timedelta(seconds=1)
                sid = now.strftime("%Y%m%d-%H%M%S")
            session = {"session_id": sid, "subject": subject, "section": section, "class_start": class_start,
                       "class_end": class_end, "started_at": now.isoformat(timespec="seconds"), "ended_at": "",
                       "status": "active", "started_by": started_by}
            self._write("sessions", sessions + [session])
        return session

    def end_session(self, session_id: str) -> dict:
        with _LOCK:
            sessions = self._read("sessions")
            session = _find(sessions, session_id=session_id)
            if not session or session["status"] != "active":
                raise StoreError("No active session", 404)
            session.update(status="ended", ended_at=self._now().isoformat(timespec="seconds"))
            self._write("sessions", sessions)
        return session

    def list_sessions(self, section: str = "", date_from: str = "", date_to: str = "", q: str = "") -> list[dict]:
        section, q = section.strip().upper(), q.strip().casefold()
        with _LOCK:
            sessions, students, records = self._read("sessions"), self._read("students"), self._read("attendance")
        out = []
        for s in sessions:
            day = s["started_at"][:10]
            if (section and s["section"].upper() != section) or (date_from and day < date_from) or (date_to and day > date_to):
                continue
            if q and q not in f"{s['subject']} {s['section']} {s['session_id']}".casefold():
                continue
            out.append({**s, "stats": stats_of(self._roster(s, students, records))})
        return sorted(out, key=lambda s: s["started_at"], reverse=True)

    # ---- attendance -------------------------------------------------------
    @staticmethod
    def _roster(session: dict, students: list[dict], records: list[dict]) -> list[dict]:
        present = {r["student_id"]: r for r in records
                   if r["session_id"] == session["session_id"] and r["status"] == "present" and r["student_id"]}
        items = []
        for s in students:
            if not ((s["active"] and _same_section(s["section"], session["section"])) or s["student_id"] in present):
                continue
            rec = present.get(s["student_id"])
            items.append({"student_id": s["student_id"], "name": s["name"], "roll_no": s["roll_no"],
                          "enrollment_no": s["enrollment_no"], "status": "present" if rec else "absent",
                          "time": rec["time"] if rec else None, "method": rec["method"] if rec else None,
                          "photo_url": f"/photos/{rec['photo']}" if rec and rec["photo"] else None})
        return sorted(items, key=_roll_key)

    def roster(self, session_id: str) -> tuple[dict, list[dict], dict]:
        """(session, roster items, stats) for any session, active or ended."""
        with _LOCK:
            session = self.get_session(session_id)
            if not session:
                raise StoreError("Session not found", 404)
            roster = self._roster(session, self._read("students"), self._read("attendance"))
        return session, roster, stats_of(roster)

    def _require_active(self, session_id: str) -> dict:
        session = self.get_session(session_id)
        if not session or session["status"] != "active":
            raise StoreError("No active session", 404)
        return session

    def _new_record(self, records: list[dict], session_id: str, student_id: str, method: str) -> dict:
        now = self._now()
        rec = {"record_id": self._next_id(records, "record_id", "R", 6), "session_id": session_id,
               "student_id": student_id, "date": now.strftime("%Y-%m-%d"), "time": now.strftime("%H:%M:%S"),
               "timestamp": now.isoformat(), "method": method, "photo": "", "status": "present", "legacy_uid": ""}
        records.append(rec)
        return rec

    def record_scan(self, session_id: str, uid: str) -> dict | None:
        """Outcome of a card tap; None when the session is not active."""
        uid = norm_uid(uid)
        with _LOCK:
            session = self.get_session(session_id)
            if not session or session["status"] != "active":
                return None
            student = _find(self._read("students"), nfc_uid=uid)
            if not student or not student["active"]:
                return {"result": "unregistered", "student": None, "record": None}
            if not _same_section(student["section"], session["section"]):
                return {"result": "wrong_section", "student": student, "record": None}
            records = self._read("attendance")
            existing = _find(records, session_id=session_id, student_id=student["student_id"], status="present")
            if existing:
                return {"result": "duplicate", "student": student, "record": existing}
            rec = self._new_record(records, session_id, student["student_id"], "nfc")
            self._write("attendance", records)
        return {"result": "recorded", "student": student, "record": rec}

    def set_photo(self, record_id: str, filename: str) -> None:
        with _LOCK:
            records = self._read("attendance")
            for r in records:
                if r["record_id"] == record_id:
                    r["photo"] = filename
            self._write("attendance", records)

    def mark_manual(self, session_id: str, student_id: str) -> None:
        with _LOCK:
            session = self._require_active(session_id)
            student = _find(self._read("students"), student_id=student_id)
            if not student or not student["active"] or not _same_section(student["section"], session["section"]):
                raise StoreError("Student is not in this session's section", 404)
            records = self._read("attendance")
            if _find(records, session_id=session_id, student_id=student_id, status="present"):
                raise StoreError("Student is already marked present", 409)
            self._new_record(records, session_id, student_id, "manual")
            self._write("attendance", records)

    def void(self, session_id: str, student_id: str | None = None) -> int:
        """Void one student's present record, or all of them when student_id is None."""
        with _LOCK:
            self._require_active(session_id)
            records = self._read("attendance")
            hit = [r for r in records if r["session_id"] == session_id and r["status"] == "present"
                   and (student_id is None or r["student_id"] == student_id)]
            if student_id and not hit:
                raise StoreError("Student is not marked present", 404)
            for r in hit:
                r["status"] = "voided"
            if hit:
                self._write("attendance", records)
        return len(hit)

    def today_counts(self) -> dict:
        today = self._now().strftime("%Y-%m-%d")
        with _LOCK:
            sessions, records = self._read("sessions"), self._read("attendance")
        return {"sessions": sum(s["started_at"].startswith(today) for s in sessions),
                "present_records": sum(r["date"] == today and r["status"] == "present" for r in records)}

    # ---- migration from the pre-rewrite layout ----------------------------
    def migrate_legacy(self, legacy_static: Path | None = None) -> bool:
        """Convert old workbooks / static files in place. Idempotent; backs up first."""
        with _LOCK:
            s_head, s_rows = self._sheet(self._path("students"))
            a_head, a_rows = self._sheet(self._path("attendance"))
            d_head, d_rows = self._sheet(self._path("admins"))
            old_students = bool(s_head) and "Student ID" not in s_head
            old_attendance = bool(a_head) and "Student UID" in a_head
            old_admins = bool(d_head) and "Password Hash" not in d_head
            moves = self._static_files(legacy_static)
            if not (old_students or old_attendance or old_admins or moves):
                return False
            if old_students or old_attendance or old_admins:
                backup = self.dir / f"backup-{self._now().strftime('%Y%m%d-%H%M%S')}"
                backup.mkdir()
                for t in ("students", "attendance", "admins"):
                    if self._path(t).exists():
                        shutil.copy2(self._path(t), backup)
                log.info("Legacy data found; originals copied to %s", backup.name)
            if old_students:
                self._write("students", self._migrate_students(s_rows))
            if old_attendance:
                self._migrate_attendance(a_rows)
            if old_admins:
                self._migrate_admins(d_rows)
            for src, dest in moves:
                if not dest.exists():
                    shutil.move(str(src), str(dest))
            return True

    def _static_files(self, legacy_static: Path | None) -> list[tuple[Path, Path]]:
        if not legacy_static:
            return []
        pattern = {"photos": r"[\w.\-]+\.(jpe?g|png)", "reports": r"[\w.\-]+\.(pdf|xlsx)"}
        return [(f, self.dir / sub / f.name) for sub, rx in pattern.items()
                if (legacy_static / sub).is_dir()
                for f in (legacy_static / sub).iterdir() if f.is_file() and re.fullmatch(rx, f.name, re.I)]

    @staticmethod
    def _migrate_students(old: list[dict]) -> list[dict]:
        rows, seen = [], set()
        for i, r in enumerate(old, start=1):
            uid = norm_uid(r.get("NFC UID") or r.get("UID"))
            active = int(bool(uid) and uid not in seen)
            if not active:
                log.warning("Legacy student row %d has a missing or duplicate UID; archived", i + 1)
            seen.add(uid)
            rows.append({"student_id": f"S{i:04d}", "name": _clean(r.get("Name"), 100),
                         "enrollment_no": _clean(r.get("Enrollment No"), 40), "roll_no": _clean(r.get("Roll No"), 20),
                         "section": _clean(r.get("Section"), 30).upper(), "subject": _clean(r.get("Subject"), 80) or "General",
                         "nfc_uid": uid, "active": active})
        return rows

    def _migrate_attendance(self, old: list[dict]) -> None:
        students = self._read("students")
        by_uid = {}
        for s in sorted(students, key=lambda s: not s["active"]):
            if s["nfc_uid"]:
                by_uid.setdefault(s["nfc_uid"], s)
        days: dict[str, list[dict]] = defaultdict(list)
        for r in old:
            day = (r.get("Date") or r.get("Timestamp", "")[:10])
            if day:
                days[day].append(r)
        sessions, records = self._read("sessions"), []
        have = {s["session_id"] for s in sessions}
        for day, rows in sorted(days.items()):
            sid = "legacy-" + day.replace("-", "")
            if sid in have:
                continue
            stamps = sorted(r.get("Timestamp") or f"{day}T{r.get('Time') or '00:00:00'}" for r in rows)
            matched = {by_uid[norm_uid(r.get("Student UID"))]["section"] for r in rows if norm_uid(r.get("Student UID")) in by_uid}
            sessions.append({"session_id": sid, "subject": "Legacy import", "section": matched.pop() if len(matched) == 1 else "Legacy",
                             "class_start": "", "class_end": "", "started_at": stamps[0], "ended_at": stamps[-1],
                             "status": "ended", "started_by": "migration"})
            taken = set()
            for r in rows:
                uid = norm_uid(r.get("Student UID"))
                student = by_uid.get(uid)
                sid_student = student["student_id"] if student else ""
                dup = bool(sid_student) and sid_student in taken
                taken.add(sid_student)
                rec = self._new_record(records, sid, sid_student, "nfc")
                rec.update(date=day, time=r.get("Time", ""), timestamp=r.get("Timestamp", ""),
                           status="voided" if dup else "present", legacy_uid="" if student else uid)
        self._write("sessions", sessions)
        self._write("attendance", records)

    def _migrate_admins(self, old: list[dict]) -> None:
        admins, seen = [], set()
        for r in old:
            name, password = _clean(r.get("Name") or r.get("Username"), 64), r.get("Password", "")
            if name and password and name.casefold() not in seen:
                seen.add(name.casefold())
                admins.append({"username": name, "password_hash": generate_password_hash(password)})
        self._write("admins", admins)
