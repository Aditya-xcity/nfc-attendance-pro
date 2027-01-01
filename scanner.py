"""NFC reader access over PC/SC (pyscard), with a hardware-free demo mode."""
import logging
import queue
import sys
import threading
import time

log = logging.getLogger(__name__)

GET_UID = [0xFF, 0xCA, 0x00, 0x00, 0x00]
REARM_SECONDS = 3.0
POLL_SECONDS = 0.25
READER_BACKOFF = (1.0, 2.0, 5.0)

_SERVICE_HINT = {
    "win32": "start the 'Smart Card' service (services.msc)",
    "darwin": "built-in PC/SC should be available; reconnect the reader",
}.get(sys.platform, "start pcscd (sudo systemctl start pcscd)")


class _NoCard(Exception):
    pass


class _ReadFailed(Exception):
    pass


def _load_pcsc():
    """Return (module_dict, None) or (None, reason). Never raises."""
    try:
        from smartcard.System import readers
        from smartcard import Exceptions as exc
    except ImportError:
        return None, "pyscard not installed"
    except Exception as e:  # e.g. missing native PC/SC libraries
        return None, f"pyscard failed to load: {e}"
    return {"readers": readers, "no_card": (exc.NoCardException, exc.CardConnectionException)}, None


def _friendly(e):
    text = str(e)
    if any(k in text.lower() for k in ("service", "establish context", "no smart card", "not running")):
        return f"PC/SC service not running: {_SERVICE_HINT}"
    return f"PC/SC error: {text or e.__class__.__name__}"


class Scanner:
    def __init__(self, demo=False):
        self.demo = demo
        self._lock = threading.Lock()
        self._thread = None
        self._stop = threading.Event()
        self._queue = queue.Queue()
        self._on_uid = self._on_status = None
        self._status = {"state": "demo", "name": "Demo reader", "detail": "No hardware; cards are simulated"}
        self._pc = None
        if not demo:
            self._pc, reason = _load_pcsc()
            self._status = ({"state": "disconnected", "name": "", "detail": "Scanner not started"} if self._pc
                            else {"state": "unavailable", "name": "", "detail": reason})

    def status(self):
        with self._lock:
            return dict(self._status)

    def inject(self, uid):
        if not self.demo:
            raise RuntimeError("inject() is only available in demo mode")
        self._queue.put(str(uid).strip().upper())

    def start(self, on_uid, on_status):
        with self._lock:
            self._on_uid, self._on_status = on_uid, on_status
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="nfc-scanner", daemon=True)
            self._thread.start()
        if self.demo or not self._pc:
            self._emit(self.status())

    def stop(self):
        with self._lock:
            t, self._thread = self._thread, None
        self._stop.set()
        self._queue.put(None)
        if t and t is not threading.current_thread():
            t.join(timeout=5)
        while not self._queue.empty():
            self._queue.get_nowait()

    def read_once(self, timeout=10.0):
        if self._thread and self._thread.is_alive():
            raise RuntimeError("read_once() cannot run while start() is active")
        deadline = time.monotonic() + timeout
        if self.demo:
            try:
                return self._queue.get(timeout=max(0.0, timeout))
            except queue.Empty:
                return None
        if not self._pc:
            return None
        while time.monotonic() < deadline:
            try:
                return self._poll_card()
            except (_NoCard, _ReadFailed):
                pass
            except Exception as e:
                log.warning("read_once: %s", e)
            time.sleep(POLL_SECONDS)
        return None

    # -- internals ---------------------------------------------------------
    def _emit(self, status):
        cb = self._on_status
        if cb:
            try:
                cb(dict(status))
            except Exception:
                log.exception("on_status callback failed")

    def _set(self, state, name="", detail=""):
        new = {"state": state, "name": name, "detail": detail}
        with self._lock:
            if new == self._status:
                return
            self._status = new
        self._emit(new)

    def _deliver(self, uid):
        try:
            self._on_uid(uid)
        except Exception:
            log.exception("on_uid callback failed")

    def _run(self):
        if self.demo:
            while not self._stop.is_set():
                uid = self._queue.get()
                if uid:
                    self._deliver(uid)
            return
        if not self._pc:
            return
        last_uid, last_time, misses = None, 0.0, 0
        while not self._stop.is_set():
            try:
                uid = self._poll_card()
                misses = 0
            except _NoCard:
                uid, misses = None, 0
            except _ReadFailed as e:
                self._set("connected", self._name, f"Card read failed: {e}")
                self._stop.wait(POLL_SECONDS)
                continue
            except LookupError as e:  # no reader or service down
                self._set(*e.args)
                self._stop.wait(READER_BACKOFF[min(misses, len(READER_BACKOFF) - 1)])
                misses += 1
                continue
            self._set("connected", self._name, "Ready")
            now = time.monotonic()
            if uid is None:
                last_uid = None
            elif uid != last_uid or now - last_time >= REARM_SECONDS:
                last_uid, last_time = uid, now
                self._deliver(uid)
            self._stop.wait(POLL_SECONDS)

    _name = ""

    def _poll_card(self):
        """Return uid, or raise _NoCard / _ReadFailed / LookupError(state, name, detail)."""
        try:
            rdrs = list(self._pc["readers"]())
        except Exception as e:
            raise LookupError("unavailable", "", _friendly(e))
        if not rdrs:
            raise LookupError("disconnected", "", "No NFC reader detected")
        chosen = next((r for r in rdrs if "contactless" in str(r).lower()), rdrs[0])
        self._name = str(chosen)
        conn = chosen.createConnection()
        try:
            conn.connect()
        except self._pc["no_card"]:
            raise _NoCard()
        except Exception as e:
            raise _ReadFailed(str(e) or e.__class__.__name__)
        try:
            data, sw1, sw2 = conn.transmit(GET_UID)
        except Exception as e:
            raise _ReadFailed(str(e) or e.__class__.__name__)
        finally:
            try:
                conn.disconnect()
            except Exception:
                pass
        if (sw1, sw2) != (0x90, 0x00) or not data:
            raise _ReadFailed(f"reader returned status {sw1:02X}{sw2:02X}; card may not expose a UID")
        return "".join(f"{b:02X}" for b in data)
