from __future__ import annotations

import threading
import time
import numpy as np
import pytest
from backend.camera.reader import CameraReader, mask_rtsp_url, validate_rtsp_url


class FakeCapture:
    def __init__(self, frames_before_fail: int = 2, fail_open: bool = False) -> None:
        self.frames_before_fail = frames_before_fail
        self.fail_open = fail_open
        self.opened = not fail_open
        self.released = False
        self.read_count = 0

    def isOpened(self) -> bool:
        return self.opened

    def read(self):
        if not self.opened:
            return False, None
        self.read_count += 1
        if self.read_count > self.frames_before_fail:
            return False, None
        img = np.full((64, 64, 3), self.read_count, dtype=np.uint8)
        time.sleep(0.01)
        return True, img

    def release(self) -> None:
        self.opened = False
        self.released = True


def test_validate_and_mask_rtsp_url():
    assert validate_rtsp_url("rtsp://192.168.1.10:554/stream1") == "rtsp://192.168.1.10:554/stream1"
    encoded = validate_rtsp_url("rtsp://192.168.1.10:554/ch1", username="admin", password="p@ss:word/1")
    assert "p%40ss%3Aword%2F1" in encoded
    assert "p%40ss" not in mask_rtsp_url(encoded)
    assert "***:***@" in mask_rtsp_url(encoded)

    with pytest.raises(ValueError):
        validate_rtsp_url("http://192.168.1.10/video")
    with pytest.raises(ValueError):
        validate_rtsp_url("file:///C:/secret.mp4")
    with pytest.raises(ValueError):
        validate_rtsp_url("rtsp:///no-host")


def test_read_failure_triggers_reconnect_and_new_session():
    sessions: list[str] = []
    caps: list[FakeCapture] = []

    def factory(_url: str):
        cap = FakeCapture(frames_before_fail=2)
        caps.append(cap)
        return cap

    reader = CameraReader(
        camera_id="living_room",
        reconnect_seconds=[0.05, 0.05],
        on_session_reset=lambda sid: sessions.append(sid),
        capture_factory=factory,
    )
    reader.start("rtsp://127.0.0.1:8554/fall_demo")
    try:
        deadline = time.monotonic() + 2.0
        while len(sessions) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert len(sessions) >= 2
        assert sessions[0] != sessions[1]
        assert caps[0].released is True
    finally:
        reader.stop()
    assert reader.get_status()["state"] == "STOPPED"


def test_open_failure_reaches_error_without_hanging():
    reader = CameraReader(
        camera_id="living_room",
        reconnect_seconds=[0.02, 0.02],
        capture_factory=lambda _url: FakeCapture(fail_open=True),
    )
    reader.start("rtsp://127.0.0.1:8554/missing")
    try:
        deadline = time.monotonic() + 1.5
        while reader.get_status()["state"] != "ERROR" and time.monotonic() < deadline:
            time.sleep(0.02)
        st = reader.get_status()
        assert st["state"] == "ERROR"
        assert st["reconnect_attempts"] > 2
    finally:
        reader.stop()


def test_rapid_camera_switch_never_leaves_duplicate_threads():
    reader = CameraReader(
        camera_id="living_room",
        reconnect_seconds=[0.05],
        capture_factory=lambda _url: FakeCapture(frames_before_fail=100),
    )
    try:
        for i in range(5):
            reader.start(f"rtsp://127.0.0.1:8554/cam_{i}")
        cam_threads = [t for t in threading.enumerate() if t.name == "CameraReaderThread" and t.is_alive()]
        assert len(cam_threads) == 1
    finally:
        reader.stop()
