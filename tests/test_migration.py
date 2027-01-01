"""Migration from the pre-rewrite workbook layout, built synthetically here."""
import openpyxl
import pytest
from werkzeug.security import check_password_hash

import app as app_module
from store import Store


def sheet(path, header, rows):
    wb = openpyxl.Workbook()
    wb.active.append(header)
    for r in rows:
        wb.active.append(r)
    wb.save(path)


@pytest.fixture
def legacy(tmp_path):
    data, static = tmp_path / "data", tmp_path / "static"
    data.mkdir()
    (static / "photos").mkdir(parents=True)
    (static / "reports").mkdir()
    (static / "photos" / "old_shot.jpg").write_bytes(b"\xff\xd8fake")
    (static / "reports" / "old.pdf").write_bytes(b"%PDF-1.4 fake")
    sheet(data / "students.xlsx", ["Name", "Enrollment No", "Roll No", "Section", "Subject", "NFC UID"],
          [["Old One", "E1", "1", "a", "Math", "AAAA0001"], ["Old Two", "E2", "2", "a", "Math", "aa:aa:00:02"],
           ["Old Three", "E3", "3", "a", "Math", "AAAA0001"]])  # third row reuses a UID
    sheet(data / "attendance.xlsx", ["Student UID", "Date", "Time", "Timestamp"],
          [["AAAA0001", "2024-03-01", "09:00:00", "2024-03-01T09:00:00"],
           ["AAAA0002", "2024-03-01", "09:01:00", "2024-03-01T09:01:00"],
           ["AAAA0001", "2024-03-01", "09:05:00", "2024-03-01T09:05:00"],  # same card twice, same day
           ["ZZZZ9999", "2024-03-01", "09:02:00", "2024-03-01T09:02:00"],  # card nobody owns
           ["AAAA0002", "2024-03-02", "09:00:00", "2024-03-02T09:00:00"]])
    sheet(data / "admins.xlsx", ["Name", "Password", "NFCCard"], [["boss", "plaintext-pw", "CAFEBABE"]])
    return data, static


def dump(store, table):
    return store._read(table)


def test_migration_keeps_every_row_and_hashes_passwords(legacy):
    data, static = legacy
    store = Store(data)
    assert store.migrate_legacy(static) is True

    students = dump(store, "students")
    assert [s["student_id"] for s in students] == ["S0001", "S0002", "S0003"]
    assert students[1]["nfc_uid"] == "AAAA0002" and students[2]["active"] == 0  # duplicate UID archived, not dropped
    assert {s["section"] for s in students} == {"A"}

    records, sessions = dump(store, "attendance"), dump(store, "sessions")
    assert len(records) == 5
    assert sorted(s["session_id"] for s in sessions) == ["legacy-20240301", "legacy-20240302"]
    assert all(s["status"] == "ended" and s["subject"] == "Legacy import" for s in sessions)
    orphan = [r for r in records if r["legacy_uid"]]
    assert [(r["legacy_uid"], r["student_id"]) for r in orphan] == [("ZZZZ9999", "")]
    day1 = [r for r in records if r["session_id"] == "legacy-20240301" and r["student_id"] == "S0001"]
    assert sorted(r["status"] for r in day1) == ["present", "voided"]  # a second tap never counts twice

    (admin,) = dump(store, "admins")
    assert admin["password_hash"] != "plaintext-pw" and check_password_hash(admin["password_hash"], "plaintext-pw")
    raw = openpyxl.load_workbook(data / "admins.xlsx").active
    assert [c.value for c in raw[1]] == ["Username", "Password Hash"]
    assert "CAFEBABE" not in {c.value for row in raw.iter_rows() for c in row}

    assert (data / "photos" / "old_shot.jpg").exists() and not (static / "photos" / "old_shot.jpg").exists()
    assert (data / "reports" / "old.pdf").exists()


def test_backup_folder_holds_original_files(legacy):
    data, static = legacy
    Store(data).migrate_legacy(static)
    (backup,) = data.glob("backup-*")
    original = openpyxl.load_workbook(backup / "admins.xlsx").active
    assert original["B2"].value == "plaintext-pw"  # the backup is the untouched original
    assert {p.name for p in backup.iterdir()} == {"students.xlsx", "attendance.xlsx", "admins.xlsx"}


def test_second_run_is_a_noop(legacy):
    data, static = legacy
    store = Store(data)
    store.migrate_legacy(static)
    before = {t: dump(store, t) for t in ("students", "attendance", "sessions", "admins")}
    assert Store(data).migrate_legacy(static) is False
    assert {t: dump(store, t) for t in before} == before
    assert len(list(data.glob("backup-*"))) == 1


def test_fresh_install_needs_no_migration(tmp_path):
    assert Store(tmp_path).migrate_legacy(tmp_path / "static") is False
    assert not list(tmp_path.glob("backup-*"))


def test_custom_data_dir_never_moves_repo_static_files(tmp_path, monkeypatch):
    base = tmp_path / "repo"
    (base / "static" / "photos").mkdir(parents=True)
    (base / "static" / "photos" / "keep.jpg").write_bytes(b"x")
    monkeypatch.setattr(app_module.config, "BASE_DIR", base)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "elsewhere"))
    app_module.create_app()
    assert (base / "static" / "photos" / "keep.jpg").exists()
