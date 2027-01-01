import logging

import pytest

from conftest import Api

ANON_API = [("GET", "/api/status"), ("GET", "/api/dashboard"), ("GET", "/api/sections"), ("GET", "/api/students"),
            ("POST", "/api/students"), ("PUT", "/api/students/S0001"), ("DELETE", "/api/students/S0001"),
            ("POST", "/api/students/S0001/restore"), ("POST", "/api/students/scan-uid"),
            ("POST", "/api/students/import"), ("GET", "/api/students/export.xlsx"), ("POST", "/api/sessions"),
            ("GET", "/api/sessions/active"), ("POST", "/api/sessions/active/attendance"),
            ("DELETE", "/api/sessions/active/attendance/S0001"), ("POST", "/api/sessions/active/reset"),
            ("POST", "/api/sessions/active/end"), ("GET", "/api/sessions"), ("GET", "/api/sessions/x"),
            ("GET", "/api/sessions/x/export.xlsx"), ("POST", "/api/sessions/x/report"), ("GET", "/api/reports"),
            ("DELETE", "/api/reports/a.pdf"), ("GET", "/api/demo/cards"), ("POST", "/api/demo/scan"),
            ("GET", "/photos/a.jpg"), ("GET", "/reports/files/a.pdf"), ("GET", "/camera/stream")]
PAGES = ["/", "/session/new", "/session/live", "/students", "/students/new", "/history", "/history/x", "/reports"]


def test_login_success_and_failure(anon):
    token = anon.fetch_csrf()
    wrong = anon.client.post("/login", data={"username": "demo", "password": "nope", "csrf_token": token})
    assert wrong.status_code == 401 and b"Incorrect username or password" in wrong.data
    assert anon.get("/api/status").status_code == 401
    assert anon.login().status_code == 302
    assert anon.get("/api/status").status_code == 200


def test_login_without_csrf_token_is_bounced(anon):
    r = anon.client.post("/login", data={"username": "demo", "password": "demo-pass"})
    assert r.status_code == 302 and anon.get("/api/status").status_code == 401


def test_login_throttle_after_five_failures(anon):
    token = anon.fetch_csrf()
    bad = {"username": "demo", "password": "bad", "csrf_token": token}
    codes = [anon.client.post("/login", data=bad).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
    good = {"username": "demo", "password": "demo-pass", "csrf_token": token}
    assert anon.client.post("/login", data=good).status_code == 429  # throttled even with the right password


def test_password_never_logged(anon, caplog):
    secret = "Sup3r-Secret-Pw!"
    caplog.set_level(logging.DEBUG)
    anon.login("demo", secret)
    anon.login("demo", "demo-pass")
    assert secret not in caplog.text and "demo-pass" not in caplog.text


def test_cookie_flags_and_headers(anon):
    cookie = anon.login().headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie
    h = anon.get("/api/status").headers
    assert h["X-Content-Type-Options"] == "nosniff" and h["X-Frame-Options"] == "DENY"
    assert "script-src 'self'" in h["Content-Security-Policy"]


def test_csrf_required_on_non_get(api, store):
    body = {"name": "Csrf Test", "section": "T1", "nfc_uid": "AABBCCDD"}
    assert api.post("/api/students", body, csrf=False).status_code == 403
    assert api.post("/api/students", body).status_code == 201
    sid = store.list_students(section="T1")[0]["student_id"]
    assert api.delete(f"/api/students/{sid}", csrf=False).status_code == 403
    assert api.client.post("/logout").status_code == 403
    assert api.get("/api/status").status_code == 200  # the rejected logout must not have logged us out
    wrong = api.client.post("/api/sessions/active/reset", headers={"X-CSRF-Token": "not-the-token"})
    assert wrong.status_code == 403


@pytest.mark.parametrize("method,url", ANON_API)
def test_api_and_files_reject_anonymous(anon, method, url):
    r = anon.client.open(url, method=method)
    assert r.status_code == 401, (method, url, r.status_code)


@pytest.mark.parametrize("url", PAGES)
def test_pages_redirect_to_login(anon, url):
    r = anon.get(url)
    assert r.status_code == 302 and r.headers["Location"].startswith("/login")


def test_open_redirect_blocked(anon):
    token = anon.fetch_csrf()
    r = anon.client.post("/login?next=//evil.example", data={"username": "demo", "password": "demo-pass", "csrf_token": token})
    assert r.headers["Location"] == "/"


def test_socketio_rejects_anonymous_accepts_user(flask_app):
    sio = flask_app.extensions["socketio"]
    assert not sio.test_client(flask_app, flask_test_client=flask_app.test_client()).is_connected()
    http = flask_app.test_client()
    Api(http).login()
    assert sio.test_client(flask_app, flask_test_client=http).is_connected()


@pytest.mark.parametrize("name", ["../secret.txt", "..%2fsecret.txt", "%2e%2e/secret.txt", "/etc/passwd", "..\\secret.jpg",
                                  "a.jpg.exe", "photo.txt", "a/b.jpg", "C:%5Cx.jpg"])
def test_photo_traversal_and_extension(api, store, name):
    (store.dir / "secret.txt").write_text("top secret")
    r = api.get(f"/photos/{name}")
    assert r.status_code in (400, 404) and b"top secret" not in r.data


@pytest.mark.parametrize("name", ["../students.xlsx", "..%2fstudents.xlsx", "%2e%2e/students.xlsx", "/etc/passwd",
                                  "..\\students.xlsx", "report.exe", "report.pdf.txt", "sub/report.pdf"])
def test_report_traversal_on_get_and_delete(api, store, name):
    assert api.get(f"/reports/files/{name}").status_code in (400, 404)
    assert api.delete(f"/api/reports/{name}").status_code in (400, 404)
    assert (store.dir / "students.xlsx").exists()


def test_valid_photo_and_report_are_served(api, store):
    (store.photos / "ok.jpg").write_bytes(b"\xff\xd8jpegdata")
    r = api.get("/photos/ok.jpg")
    assert r.status_code == 200 and "private" in r.headers["Cache-Control"]
    (store.reports / "r.pdf").write_bytes(b"%PDF-1.4")
    assert api.get("/reports/files/r.pdf").status_code == 200
    assert api.delete("/api/reports/r.pdf").status_code == 200 and not (store.reports / "r.pdf").exists()
