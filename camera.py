"""Webcam access (OpenCV, lazily imported) with a Pillow-generated demo camera."""
import io
import logging
import re
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)

JPEG_QUALITY = 85
MAX_FPS = 10
IDLE_RELEASE_SECONDS = 30
FAIL_CACHE_SECONDS = 15
SIZE = (640, 480)

MSG_IN_USE = "Camera is in use by another application"
MSG_NONE = "No camera found"
MSG_PERMISSION = "Camera permission denied - allow camera access for your terminal/IDE in system settings"


class CameraError(Exception):
    pass


class Camera:
    def __init__(self, photo_dir, demo=False, index=0):
        self.photo_dir = Path(photo_dir)
        self.demo = demo
        self.index = index
        self._lock = threading.RLock()
        self._cap = None
        self._last_used = 0.0
        self._watchdog = None
        self._known_ok = False
        self._failure = None  # (CameraError, state, monotonic time)

    # -- public ------------------------------------------------------------
    def status(self):
        if self.demo:
            return {"state": "demo", "detail": "Generated placeholder; no camera hardware"}
        try:
            import cv2  # noqa: F401
        except Exception:
            return {"state": "unavailable", "detail": "OpenCV not installed"}
        with self._lock:
            if self._cap is not None or self._known_ok:
                return {"state": "ready", "detail": "Camera available"}
            if self._failure and time.monotonic() - self._failure[2] < FAIL_CACHE_SECONDS:
                return {"state": self._failure[1], "detail": str(self._failure[0])}
            try:
                self._open()
                return {"state": "ready", "detail": "Camera available"}
            except CameraError as e:
                return {"state": self._failure[1] if self._failure else "unavailable", "detail": str(e)}
            except Exception as e:
                return {"state": "unavailable", "detail": str(e)}

    def capture(self, student_id):
        safe = re.sub(r"[^A-Za-z0-9_-]", "", str(student_id))[:40] or "unknown"
        name = f"{datetime.now().strftime('%Y%m%d_%H%M%S_%f')[:-3]}_{safe}.jpg"
        data = self._demo_jpeg() if self.demo else self._real_jpeg(fresh=True)
        try:
            self.photo_dir.mkdir(parents=True, exist_ok=True)
            (self.photo_dir / name).write_bytes(data)
        except OSError as e:
            raise CameraError(f"Could not save photo: {e.strerror or e}")
        return name

    def frames(self):
        delay = 1.0 / MAX_FPS
        try:
            while True:
                started = time.monotonic()
                yield self._demo_jpeg() if self.demo else self._real_jpeg()
                time.sleep(max(0.0, delay - (time.monotonic() - started)))
        except GeneratorExit:
            return

    def release(self):
        with self._lock:
            cap, self._cap = self._cap, None
        if cap is not None:
            try:
                cap.release()
            except Exception:
                log.exception("camera release failed")
            log.info("Camera released")

    # -- real device -------------------------------------------------------
    def _fail(self, message, state="unavailable"):
        err = CameraError(message)
        self._failure = (err, state, time.monotonic())
        self._known_ok = False
        raise err

    def _open(self):
        with self._lock:
            if self._cap is not None:
                return self._cap
            try:
                import cv2
            except Exception:
                self._fail("OpenCV not installed (pip install opencv-python)")
            backends = [cv2.CAP_ANY] + ([cv2.CAP_DSHOW] if sys.platform == "win32" else [])
            cap = None
            for backend in backends:
                try:
                    cand = cv2.VideoCapture(self.index, backend)
                except Exception:
                    continue
                if cand.isOpened():
                    cap = cand
                    break
                cand.release()
            if cap is None:
                if sys.platform == "darwin":
                    self._fail(MSG_PERMISSION, "permission_denied")
                self._fail(f"{MSG_NONE} (or it is in use by another application)")
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, SIZE[0])
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, SIZE[1])
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            for _ in range(3):  # let exposure settle, drop stale frames
                ok, _frame = cap.read()
            if not ok:
                cap.release()
                if sys.platform == "darwin":
                    self._fail(MSG_PERMISSION, "permission_denied")
                self._fail(MSG_IN_USE)
            self._cap, self._known_ok, self._failure = cap, True, None
            self._last_used = time.monotonic()
            if not (self._watchdog and self._watchdog.is_alive()):
                self._watchdog = threading.Thread(target=self._idle_watch, name="camera-idle", daemon=True)
                self._watchdog.start()
            return cap

    def _idle_watch(self):
        while True:
            time.sleep(2)
            with self._lock:
                if self._cap is None:
                    return
                if time.monotonic() - self._last_used >= IDLE_RELEASE_SECONDS:
                    self.release()
                    return

    def _real_jpeg(self, fresh=False):
        with self._lock:
            cap = self._open()
            import cv2
            ok, frame = cap.read()
            if ok and fresh:
                ok, frame = cap.read()  # second read: newest frame, not a buffered one
            self._last_used = time.monotonic()
            if not ok or frame is None:
                self.release()
                self._fail(MSG_IN_USE)
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
        if not ok:
            raise CameraError("Could not encode camera frame")
        return buf.tobytes()

    # -- demo --------------------------------------------------------------
    def _demo_jpeg(self):
        try:
            from PIL import Image, ImageDraw, ImageFont
        except Exception:
            raise CameraError("Pillow is required for the demo camera")
        w, h = SIZE
        img = Image.new("RGB", (w, h), (226, 232, 240))
        d = ImageDraw.Draw(img)
        shift = int(time.monotonic() * 40) % 80
        for x in range(-h + shift - 80, w, 80):
            d.polygon([(x, h), (x + 40, h), (x + 40 + h, 0), (x + h, 0)], fill=(214, 222, 233))
        try:
            font = ImageFont.load_default(size=28)
        except TypeError:
            font = ImageFont.load_default()
        text = "DEMO CAMERA - no hardware"
        box = d.textbbox((0, 0), text, font=font)
        d.text(((w - box[2] + box[0]) / 2, (h - box[3] + box[1]) / 2), text, fill=(71, 85, 105), font=font)
        out = io.BytesIO()
        img.save(out, "JPEG", quality=JPEG_QUALITY)
        return out.getvalue()
