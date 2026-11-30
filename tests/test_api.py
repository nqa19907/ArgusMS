from threading import Event
from time import monotonic, sleep

import numpy as np
from fastapi.testclient import TestClient
from backend.config import AISettings, AppSettings
from backend.main import create_app


def test_api_contracts_and_ack(tmp_path):
    app_cfg = AppSettings(sqlite_path=str(tmp_path / "api.db"), rtsp_url="")
    ai_cfg = AISettings(mode="mock")
    app = create_app(app_settings=app_cfg, ai_settings=ai_cfg)
    client = TestClient(app)

    assert client.get("/health").status_code == 200
    assert client.get("/api/v1/preview.jpg").status_code == 401

    code, _, inst_id = app.state.storage.create_pairing_code(120)
    claim = client.post(
        "/api/v1/pairing/claim",
        json={"pairing_code": code, "expected_installation_id": inst_id},
    ).json()
    headers = {"Authorization": f"Bearer {claim['device_secret']}"}

    r_bad_cam = client.put("/api/v1/camera", json={"rtsp_url": "http://invalid-scheme"}, headers=headers)
    assert r_bad_cam.status_code == 422

    r_test_notif = client.post("/api/v1/notifications/test", headers=headers)
    assert r_test_notif.status_code == 202
    evt_id = r_test_notif.json()["event_id"]

    r_ack1 = client.post(f"/api/v1/events/{evt_id}/ack", headers=headers)
    r_ack2 = client.post(f"/api/v1/events/{evt_id}/ack", headers=headers)
    assert r_ack1.status_code == 200
    assert r_ack2.status_code == 200

def test_switch_camera_returns_while_old_capture_is_still_reading(tmp_path):
    entered = Event()
    release_read = Event()
    old_read_finished = Event()
    new_started = Event()

    class Capture:
        def __init__(self, old):
            self.old = old

        def isOpened(self):
            return True

        def read(self):
            if self.old:
                entered.set()
                release_read.wait(5)
                old_read_finished.set()
            else:
                sleep(0.02)
            return True, np.zeros((32, 32, 3), dtype=np.uint8)

        def release(self):
            pass

    def capture_factory(url):
        old = url.endswith("/old")
        if not old:
            new_started.set()
        return Capture(old)

    app = create_app(
        app_settings=AppSettings(sqlite_path=str(tmp_path / "switch.db"), rtsp_url=""),
        ai_settings=AISettings(mode="mock"),
        capture_factory=capture_factory,
    )
    with TestClient(app) as client:
        code, _, inst_id = app.state.storage.create_pairing_code(120)
        claim = client.post("/api/v1/pairing/claim", json={"pairing_code": code,
                            "expected_installation_id": inst_id}).json()
        headers = {"Authorization": f"Bearer {claim['device_secret']}"}
        try:
            for source in ("old", "new"):
                response = client.put("/api/v1/camera", headers=headers,
                                      json={"rtsp_url": f"rtsp://fixture.invalid/{source}"})
                assert response.status_code == 202
                assert response.json()["state"] == "CONNECTING"
                if source == "old":
                    assert entered.wait(2)
            status = client.get("/api/v1/status", headers=headers).json()
            assert status["camera"]["state"] == "CONNECTING"
            assert client.get("/health").status_code == 200
            assert not old_read_finished.is_set()
            assert client.get("/api/v1/preview.jpg", headers=headers).status_code == 503
        finally:
            release_read.set()
        assert new_started.wait(2)
        deadline = monotonic() + 2
        while monotonic() < deadline:
            preview = client.get("/api/v1/preview.jpg", headers=headers)
            if preview.status_code == 200:
                break
            sleep(0.02)
        assert preview.status_code == 200
