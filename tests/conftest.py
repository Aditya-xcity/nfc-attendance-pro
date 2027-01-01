"""Shared fixtures: every test gets its own temp DATA_DIR, the demo scanner/camera and synthetic data."""
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app as app_module  # noqa: E402


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for var in ("DATA_DIR", "NFC_DEMO", "ADMIN_USERNAME", "ADMIN_PASSWORD", "SECRET_KEY"):
        monkeypatch.delenv(var, raising=False)


class Api:
    """Thin wrapper around the Flask test client that sends the CSRF header."""

    def __init__(self, client):
        self.client = client
        self.csrf = ""

    def fetch_csrf(self):
        self.client.get("/login")
        with self.client.session_transaction() as s:
            self.csrf = s["csrf"]
        return self.csrf

    def login(self, username="demo", password="demo-pass"):
        token = self.fetch_csrf()
        resp = self.client.post("/login", data={"username": username, "password": password, "csrf_token": token})
        if resp.status_code == 302:  # login rotates the session, so pick up the new CSRF token
            self.client.get("/")
            with self.client.session_transaction() as s:
                self.csrf = s.get("csrf", "")
        return resp

    def call(self, method, url, body=None, csrf=True, **kw):
        headers = {"X-CSRF-Token": self.csrf} if csrf else {}
        return self.client.open(url, method=method, json=body, headers=headers, **kw)

    def get(self, url, **kw):
        return self.client.get(url, **kw)

    def post(self, url, body=None, **kw):
        return self.call("POST", url, body, **kw)

    def put(self, url, body=None, **kw):
        return self.call("PUT", url, body, **kw)

    def delete(self, url, **kw):
        return self.call("DELETE", url, **kw)


@pytest.fixture(scope="session")
def seeded_dir(tmp_path_factory):
    """Demo data (synthetic students + demo admin) built once; each test gets a private copy."""
    root = tmp_path_factory.mktemp("seed")
    app_module.create_app(data_dir=root, demo=True)
    return root


@pytest.fixture
def flask_app(tmp_path, seeded_dir):
    shutil.copytree(seeded_dir, tmp_path, dirs_exist_ok=True)
    return app_module.create_app(data_dir=tmp_path, demo=True)


@pytest.fixture
def svc(flask_app):
    return flask_app.extensions["services"]


@pytest.fixture
def store(svc):
    return svc.store


@pytest.fixture
def anon(flask_app):
    return Api(flask_app.test_client())


@pytest.fixture
def api(flask_app):
    a = Api(flask_app.test_client())
    assert a.login().status_code == 302
    return a


@pytest.fixture
def start_session(api):
    """Start a session (default section DEMO-A) and return the session dict."""
    def start(section="DEMO-A"):
        r = api.post("/api/sessions", {"subject": "Testing", "section": section, "class_start": "09:00", "class_end": "10:00"})
        assert r.status_code == 201, r.get_json()
        return r.get_json()["session"]
    return start


def uid_of(store, section="DEMO-A", index=0):
    return store.list_students(section=section)[index]["nfc_uid"]
