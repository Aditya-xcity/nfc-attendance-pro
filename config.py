"""Runtime configuration, read from the environment (a .env file is optional)."""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

BASE_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Config:
    data_dir: Path  # workbooks, photos/ and reports/ (DATA_DIR/demo in demo mode)
    host: str
    port: int
    secret_key: str
    demo: bool
    camera_index: int
    debug: bool
    admin_username: str
    admin_password: str


def _flag(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


def _secret_key(root: Path) -> str:
    env = os.environ.get("SECRET_KEY")
    if env:
        return env
    path = root / ".secret_key"
    if path.exists():
        return path.read_text().strip()
    key = secrets.token_hex(32)
    path.write_text(key)
    return key


def load(data_dir: str | Path | None = None, demo: bool | None = None) -> Config:
    root = Path(data_dir or os.environ.get("DATA_DIR") or BASE_DIR / "data").resolve()
    demo = _flag(os.environ.get("NFC_DEMO")) if demo is None else demo
    root.mkdir(parents=True, exist_ok=True)
    return Config(
        data_dir=root / "demo" if demo else root,
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000")),
        secret_key=_secret_key(root),
        demo=demo,
        camera_index=int(os.environ.get("CAMERA_INDEX", "0")),
        debug=_flag(os.environ.get("FLASK_DEBUG")),
        admin_username=os.environ.get("ADMIN_USERNAME", "").strip(),
        admin_password=os.environ.get("ADMIN_PASSWORD", ""),
    )
