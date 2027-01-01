import io

import openpyxl



def new_student(api, **over):
    body = {"name": "Test Person", "enrollment_no": "T-1", "roll_no": "1", "section": "T1", "nfc_uid": "AA11BB22", **over}
    return api.post("/api/students", body)


def test_create_update_archive_restore(api):
    r = new_student(api)
    assert r.status_code == 201
    sid = r.get_json()["student"]["student_id"]
    assert api.put(f"/api/students/{sid}", {"roll_no": "7"}).get_json()["student"]["roll_no"] == "7"
    assert api.delete(f"/api/students/{sid}").status_code == 200
    assert sid not in [s["student_id"] for s in api.get("/api/students?section=T1").get_json()["students"]]
    archived = api.get("/api/students?section=T1&include_inactive=1").get_json()["students"]
    assert archived[0]["student_id"] == sid and archived[0]["active"] is False
    assert api.post(f"/api/students/{sid}/restore").status_code == 200
    assert len(api.get("/api/students?section=T1").get_json()["students"]) == 1


def test_validation_and_unknown_student(api):
    assert api.post("/api/students", {"name": "No Card", "section": "T1"}).status_code == 422
    assert api.post("/api/students", {"name": "Short", "section": "T1", "nfc_uid": "AB"}).status_code == 422
    assert api.put("/api/students/S9999", {"name": "x"}).status_code == 404
    assert api.delete("/api/students/S9999").status_code == 404


def test_duplicate_uid_and_enrollment_are_409(api):
    new_student(api)
    dup_uid = new_student(api, enrollment_no="T-2")
    assert dup_uid.status_code == 409 and "AA11BB22" in dup_uid.get_json()["error"]
    dup_enr = new_student(api, nfc_uid="CC33DD44", enrollment_no="t-1")
    assert dup_enr.status_code == 409 and "Enrollment" in dup_enr.get_json()["error"]
    assert new_student(api, nfc_uid="CC33DD44", enrollment_no="").status_code == 201
    assert new_student(api, nfc_uid="EE55FF66", enrollment_no="").status_code == 201  # blank enrollments may repeat


def test_archived_uid_stays_reserved(api):
    sid = new_student(api).get_json()["student"]["student_id"]
    api.delete(f"/api/students/{sid}")
    assert new_student(api, enrollment_no="T-9").status_code == 409


def test_same_name_students_are_told_apart_by_student_id(api, store, start_session):
    a = new_student(api, name="Same Name", enrollment_no="T-1", nfc_uid="AA11BB22").get_json()["student"]
    b = new_student(api, name="Same Name", enrollment_no="T-2", nfc_uid="CC33DD44").get_json()["student"]
    start_session("T1")
    assert store.record_scan(store.active_session()["session_id"], "CC33DD44")["student"]["student_id"] == b["student_id"]
    roster = api.get("/api/sessions/active").get_json()["roster"]
    present = {r["student_id"] for r in roster if r["status"] == "present"}
    assert present == {b["student_id"]} and a["student_id"] not in present
    assert api.delete(f"/api/sessions/active/attendance/{b['student_id']}").status_code == 200
    assert api.post("/api/sessions/active/attendance", {"student_id": a["student_id"]}).status_code == 200
    assert {r["student_id"] for r in api.get("/api/sessions/active").get_json()["roster"] if r["status"] == "present"} == {a["student_id"]}


def test_search_and_section_filter(api):
    assert len(api.get("/api/students?section=DEMO-B").get_json()["students"]) == 8
    hits = api.get("/api/students?q=demo student 03").get_json()["students"]
    assert [s["name"] for s in hits] == ["Demo Student 03"]


def test_scan_uid_in_demo_returns_unused_uid(api, store):
    uid = api.post("/api/students/scan-uid").get_json()["uid"]
    assert store.student_by_uid(uid, include_inactive=True) is None


def _xlsx(rows):
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def test_import_adds_valid_rows_and_reports_errors(api):
    head = ["Name", "Enrollment No", "Roll No", "Section", "Subject", "NFC UID"]
    f = _xlsx([head, ["Imp One", "I-1", "1", "imp", "Math", "11223344"], ["Imp Two", "I-2", "2", "imp", "Math", "11223344"],
               ["", "I-3", "3", "imp", "Math", "55667788"]])
    r = api.client.post("/api/students/import", data={"file": (f, "s.xlsx")}, headers={"X-CSRF-Token": api.csrf})
    body = r.get_json()
    assert (body["added"], body["skipped"]) == (1, 2) and {e["row"] for e in body["errors"]} == {3, 4}
    bad = api.client.post("/api/students/import", data={"file": (io.BytesIO(b"x"), "s.csv")}, headers={"X-CSRF-Token": api.csrf})
    assert bad.status_code == 422


def test_students_export_guards_formulas(api):
    new_student(api, name="=cmd()", nfc_uid="AA11BB22")
    wb = openpyxl.load_workbook(io.BytesIO(api.get("/api/students/export.xlsx").data))
    cells = {c.value for row in wb.active.iter_rows(min_row=2) for c in row}
    assert "'=cmd()" in cells and "=cmd()" not in cells
