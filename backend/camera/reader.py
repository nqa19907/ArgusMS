from __future__ import annotations

import os
import threading
import time
from typing import Any, Callable
from urllib.parse import quote, urlparse, urlunparse
import uuid
import cv2
from backend.camera.latest import LatestValue
from backend.contracts import FramePacket, utc_now_iso


def validate_rtsp_url(
    url: str,
    username: str | None = None,
    password: str | None = None,
    max_length: int = 512,
) -> str:
    cleaned = url.strip()
    if not cleaned or len(cleaned) > max_length:
        raise ValueError(f"RTSP URL must be between 1 and {max_length} characters")

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in ("rtsp", "rtsps") or not parsed.hostname:
        raise ValueError("URL must use rtsp:// or rtsps:// scheme and include a valid hostname")

    if username is not None and username != "":
        enc_user = quote(username, safe="")
        host_port = f"{parsed.hostname}:{parsed.port}" if parsed.port else parsed.hostname
        if password is not None and password != "":
            enc_pass = quote(password, safe="")
            netloc = f"{enc_user}:{enc_pass}@{host_port}"
        else:
            netloc = f"{enc_user}@{host_port}"
        cleaned = urlunparse((parsed.scheme, netloc, parsed.path, parsed.params, parsed.query, parsed.fragment))
    return cleaned


def mask_rtsp_url(url: str) -> str:
    if not url:
        return ""
    try:
        parsed = urlparse(url)
        if parsed.username or parsed.password:
            host_port = f"{parsed.hostname}:{parsed.port}" if parsed.port else (parsed.hostname or "")
            return urlunparse((parsed.scheme, f"***:***@{host_port}", parsed.path, "", "", ""))
        return url
    except Exception:
        return "rtsp://***"


class CameraReader:
    def __init__(
        self,
        camera_id: str = "living_room",
        rtsp_transport: str = "tcp",
        open_timeout_ms: int = 5000,
        read_timeout_ms: int = 3000,
        reconnect_seconds: list[float] | None = None,
        stale_frame_seconds: float = 3.0,
        on_session_reset: Callable[[str], None] | None = None,
        capture_factory: Callable[[str], Any] | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.camera_id = camera_id
        self.rtsp_transport = rtsp_transport
        self.open_timeout_ms = open_timeout_ms
        self.read_timeout_ms = read_timeout_ms
        self.reconnect_seconds = list(reconnect_seconds or [1.0, 2.0, 4.0, 8.0, 15.0])
        self.stale_frame_seconds = stale_frame_seconds
        self._on_session_reset = on_session_reset
        self._capture_factory = capture_factory
        self._clock = clock or time.monotonic

        self.latest_frame = LatestValue[FramePacket]()
        self._lock = threading.Lock()
        self._switch_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._source_url: str = ""
        self._state: str = "STOPPED"
        self._reconnect_attempts: int = 0
        self._last_frame_mono: float | None = None
        self._frame_id: int = 0
        self._session_id: str = ""

    def _new_session(self) -> str:
        session_id = f"sess-{uuid.uuid4().hex[:8]}"
        with self._lock:
            self._session_id = session_id
            self._frame_id = 0
        if self._on_session_reset is not None:
            try:
                self._on_session_reset(session_id)
            except Exception:
                pass
        return session_id

    def start(self, source_url: str) -> None:
        with self._switch_lock:
            self._stop_locked()
            self._source_url = source_url.strip()
            if not self._source_url:
                with self._lock:
                    self._state = "STOPPED"
                return
            stop_event = threading.Event()
            self._stop_event = stop_event
            with self._lock:
                self._state = "CONNECTING"
                self._reconnect_attempts = 0
                self._last_frame_mono = None
            self._thread = threading.Thread(
                target=self._capture_loop,
                args=(self._source_url, stop_event),
                name="CameraReaderThread",
                daemon=True,
            )
            self._thread.start()

    def stop(self) -> None:
        with self._switch_lock:
            self._stop_locked()

    def _stop_locked(self) -> None:
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            join_timeout = max(self.read_timeout_ms / 1000.0 + 1.0, 2.0)
            thread.join(timeout=join_timeout)
        self._thread = None
        self.latest_frame.clear()
        with self._lock:
            self._state = "STOPPED"
            self._reconnect_attempts = 0
            self._last_frame_mono = None

    def read_latest(self) -> FramePacket | None:
        pkt, _ = self.latest_frame.get()
        return pkt

    def get_status(self) -> dict:
        with self._lock:
            age_ms: int | None = None
            state = self._state
            if self._last_frame_mono is not None:
                age_s = max(0.0, self._clock() - self._last_frame_mono)
                age_ms = int(round(age_s * 1000.0))
                if state == "CONNECTED" and age_s > self.stale_frame_seconds:
                    state = "RECONNECTING"
            return {
                "id": self.camera_id,
                "state": state,
                "last_frame_age_ms": age_ms,
                "reconnect_attempts": self._reconnect_attempts,
            }

    def _open_capture(self, source_url: str) -> Any:
        if self._capture_factory is not None:
            return self._capture_factory(source_url)

        if source_url.lower().startswith(("rtsp://", "rtsps://")):
            os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = (
                f"rtsp_transport;{self.rtsp_transport}|stimeout;{int(self.open_timeout_ms) * 1000}"
            )
            try:
                params = [
                    cv2.CAP_PROP_OPEN_TIMEOUT_MSEC,
                    int(self.open_timeout_ms),
                    cv2.CAP_PROP_READ_TIMEOUT_MSEC,
                    int(self.read_timeout_ms),
                    cv2.CAP_PROP_BUFFERSIZE,
                    1,
                ]
                cap = cv2.VideoCapture(source_url, cv2.CAP_FFMPEG, params)
                if cap is not None and cap.isOpened():
                    return cap
                if cap is not None:
                    cap.release()
            except Exception:
                pass
            return cv2.VideoCapture(source_url, cv2.CAP_FFMPEG)

        if source_url.isdigit():
            return cv2.VideoCapture(int(source_url))
        return cv2.VideoCapture(source_url)

    def _wait_backoff(self, stop_event: threading.Event) -> None:
        with self._lock:
            idx = min(self._reconnect_attempts, len(self.reconnect_seconds) - 1)
            delay = self.reconnect_seconds[idx]
            self._reconnect_attempts += 1
            self._state = (
                "RECONNECTING"
                if self._reconnect_attempts <= len(self.reconnect_seconds)
                else "ERROR"
            )
        stop_event.wait(timeout=delay)

    def _capture_loop(self, source_url: str, stop_event: threading.Event) -> None:
        cap: Any = None
        session_id = self._new_session()

        try:
            while not stop_event.is_set():
                if cap is None or not cap.isOpened():
                    with self._lock:
                        self._state = "CONNECTING" if self._reconnect_attempts == 0 else "RECONNECTING"
                    try:
                        cap = self._open_capture(source_url)
                    except Exception:
                        cap = None

                    if cap is None or not cap.isOpened():
                        if cap is not None:
                            try:
                                cap.release()
                            except Exception:
                                pass
                            cap = None
                        self._wait_backoff(stop_event)
                        if not stop_event.is_set():
                            session_id = self._new_session()
                        continue

                    with self._lock:
                        self._state = "CONNECTED"
                        self._reconnect_attempts = 0

                try:
                    ok, frame = cap.read()
                except Exception:
                    ok, frame = False, None

                if not ok or frame is None or getattr(frame, "size", 0) == 0:
                    try:
                        cap.release()
                    except Exception:
                        pass
                    cap = None
                    self.latest_frame.clear()
                    self._wait_backoff(stop_event)
                    if not stop_event.is_set():
                        session_id = self._new_session()
                    continue

                now_mono = self._clock()
                now_utc = utc_now_iso()
                with self._lock:
                    self._frame_id += 1
                    fid = self._frame_id
                    self._last_frame_mono = now_mono
                    self._state = "CONNECTED"

                packet = FramePacket(
                    camera_id=self.camera_id,
                    stream_session_id=session_id,
                    frame_id=fid,
                    captured_mono=now_mono,
                    captured_at_utc=now_utc,
                    image_bgr=frame,
                )
                self.latest_frame.replace(packet)
        finally:
            if cap is not None:
                try:
                    cap.release()
                except Exception:
                    pass
