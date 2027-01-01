import threading
import time

import pytest

from conftest import uid_of

UNKNOWN = "DEMOFFFF"


def scan(svc, uid):
    """Run the real scan pipeline synchronously (the demo scanner thread only delivers uids to this method)."""
    svc.pipeline.handle_uid(uid)


def records(store, status=None):
    rows = store._read("attendance")
    return [r for r in rows if status is None or r["status"] == status]


def photos(store):
    return list(store.photos.iterdir())


def test_start_rules(api, start_session):
    assert api.post("/api/sessions", {"subject": "X", "section": "NOPE"}).status_code == 422  # empty section
    assert api.post("/api/sessions", {"subject": "X", "section": ""}).status_code == 422
    start_session()
    assert api.post("/api/sessions", {"subject": "X", "section": "DEMO-B"}).status_code == 409
    assert api.get("/session/new").headers["Location"].endswith("/session/live")


def test_scan_states(api, svc, store, start_session):
    start_session()
    good, other = uid_of(store), uid_of(store, "DEMO-B")
    results = []
    for uid in (good, good, other, UNKNOWN):
        scan(svc, uid)
        results.append(svc.pipeline.last_scan["result"])
    assert results == ["recorded", "duplicate", "wrong_section", "unregistered"]
    assert len(records(store, "present")) == 1 and len(records(store)) == 1
    assert len(photos(store)) == 1, "photos are only captured for recorded scans"
    assert records(store)[0]["photo"] == photos(store)[0].name


def test_scan_through_demo_endpoint(api, store, start_session):
    start_session()
    assert api.post("/api/demo/scan", {"uid": uid_of(store)}).status_code == 200
    for _ in range(50):
        if records(store):
            break
        time.sleep(0.1)
    assert len(records(store, "present")) == 1


def test_no_scan_recorded_without_session(svc, store):
    scan(svc, uid_of(store))
    assert records(store) == []


def test_manual_mark_and_undo_take_no_photo(api, store, start_session):
    start_session()
    sid = store.list_students(section="DEMO-A")[0]["student_id"]
    r = api.post("/api/sessions/active/attendance", {"student_id": sid})
    assert r.status_code == 200 and r.get_json()["stats"]["present"] == 1
    assert api.post("/api/sessions/active/attendance", {"student_id": sid}).status_code == 409
    other = store.list_students(section="DEMO-B")[0]["student_id"]
    assert api.post("/api/sessions/active/attendance", {"student_id": other}).status_code == 404
    assert api.delete(f"/api/sessions/active/attendance/{sid}").get_json()["stats"]["present"] == 0
    assert api.delete(f"/api/sessions/active/attendance/{sid}").status_code == 404
    assert photos(store) == [] and records(store)[0]["method"] == "manual"


def test_reset_voids_instead_of_deleting(api, svc, store, start_session):
    session = start_session()
    for i in range(3):
        scan(svc, uid_of(store, index=i))
    assert api.post("/api/sessions/active/reset").get_json()["stats"]["present"] == 0
    assert [r["status"] for r in records(store)] == ["voided"] * 3
    scan(svc, uid_of(store))  # a voided student can be scanned in again
    assert svc.pipeline.last_scan["result"] == "recorded"
    api.post("/api/sessions/active/end")
    detail = api.get(f"/api/sessions/{session['session_id']}").get_json()
    assert detail["stats"]["present"] == 1 and len(records(store)) == 4


def test_end_session_writes_pdf_and_lists_it(api, svc, store, start_session):
    session = start_session()
    scan(svc, uid_of(store))
    body = api.post("/api/sessions/active/end").get_json()
    assert body["report"] and body["report_error"] is None and body["stats"]["present"] == 1
    pdf = store.reports / body["report"]["filename"]
    assert pdf.read_bytes().startswith(b"%PDF")
    assert api.get(body["report"]["url"]).status_code == 200
    assert body["report"]["filename"] in [r["filename"] for r in api.get("/api/reports").get_json()["reports"]]
    assert api.get("/api/sessions/active").status_code == 404
    assert svc.pipeline.scanning is False
    assert api.post("/api/sessions/active/end").status_code == 404
    assert api.get(f"/api/sessions/{session['session_id']}/export.xlsx").status_code == 200


def test_history_lists_sessions_newest_first_with_stats(api, svc, store, start_session):
    start_session()
    scan(svc, uid_of(store))
    api.post("/api/sessions/active/end")
    rows = api.get("/api/sessions?section=DEMO-A").get_json()["sessions"]
    assert len(rows) == 1 and rows[0]["stats"] == {"total": 8, "present": 1, "absent": 7, "percent": 12.5}


def test_concurrent_scans_of_one_card_record_once(svc, store, start_session):
    start_session()
    uid, start = uid_of(store), threading.Barrier(12)

    def hammer():
        start.wait()
        svc.pipeline.handle_uid(uid)

    threads = [threading.Thread(target=hammer) for _ in range(12)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(records(store, "present")) == 1 and len(records(store)) == 1
    assert len(photos(store)) == 1


@pytest.mark.parametrize("name", ["<b>Bold & Co</b>", "A > B < C & D", "=cmd()|' /C calc'!A0"])
def test_hostile_names_survive_pdf_and_xlsx(api, svc, store, start_session, name):
    import io

    import openpyxl
    r = api.post("/api/students", {"name": name, "section": "EVIL", "nfc_uid": "EE11EE22", "roll_no": "1"})
    assert r.status_code == 201
    session = start_session("EVIL")
    scan(svc, "EE11EE22")
    body = api.post("/api/sessions/active/end").get_json()
    assert body["report_error"] is None and (store.reports / body["report"]["filename"]).read_bytes().startswith(b"%PDF")
    sheet = openpyxl.load_workbook(io.BytesIO(api.get(f"/api/sessions/{session['session_id']}/export.xlsx").data)).active
    names = [row[1].value for row in sheet.iter_rows(min_row=2)]
    assert (("'" + name) if name[0] == "=" else name) in names
