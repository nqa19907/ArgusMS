from __future__ import annotations

import time
import numpy as np
from fastapi.testclient import TestClient
from backend.config import AISettings, AppSettings
from backend.contracts import FramePacket, PushEndpoint, PushResult
from backend.main import create_app


class DummySender:
    def is_configured(self) -> bool:
        return True

    def send_fall(self, endpoint: PushEndpoint, event_payload: dict, sound_enabled: bool = True) -> PushResult:
        return PushResult(outcome="accepted", message_id="msg-dummy-1")


def _pair_device(client: TestClient, app, label: str = "SV3 Phone") -> tuple[str, str]:
    code, _, inst_id = app.state.storage.create_pairing_code(120)
    res = client.post(
        "/api/v1/pairing/claim",
        json={"pairing_code": code, "expected_installation_id": inst_id, "client_label": label},
    )
    assert res.status_code == 201
    data = res.json()
    return data["device_id"], data["device_secret"]


def test_status_and_protected_preview_flow(tmp_path):
    app_cfg = AppSettings(sqlite_path=str(tmp_path / "api_w2.db"), rtsp_url="")
    ai_cfg = AISettings(mode="mock")
    app = create_app(app_settings=app_cfg, ai_settings=ai_cfg, fcm_sender=DummySender())

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/api/v1/status").status_code == 401
        assert client.get("/api/v1/preview.jpg").status_code == 401
        assert client.get("/api/v1/stream.mjpeg").status_code == 401

        _, secret = _pair_device(client, app)
        headers = {"Authorization": f"Bearer {secret}"}

        assert client.get("/api/v1/preview.jpg", headers=headers).status_code == 503

        dummy_img = np.zeros((240, 320, 3), dtype=np.uint8)
        now_mono = time.monotonic()
        with app.state.pipeline.reader._lock:
            app.state.pipeline.reader._state = "CONNECTED"
            app.state.pipeline.reader._last_frame_mono = now_mono

        packet = FramePacket(
            camera_id="living_room",
            stream_session_id="sess-test1",
            frame_id=1,
            captured_mono=now_mono,
            captured_at_utc="2026-11-24T00:00:00Z",
            image_bgr=dummy_img,
        )
        app.state.pipeline.reader.latest_frame.replace(packet)
        time.sleep(0.4)

        preview_res = client.get("/api/v1/preview.jpg", headers=headers)
        assert preview_res.status_code == 200
        assert preview_res.headers["content-type"] == "image/jpeg"

        stop_res = client.post("/api/v1/camera/stop", headers=headers)
        assert stop_res.status_code == 202
        assert client.get("/api/v1/preview.jpg", headers=headers).status_code == 503

        status_data = client.get("/api/v1/status", headers=headers).json()
        assert status_data["camera"]["state"] == "STOPPED"
        assert "rtsp://" not in str(status_data)


def test_device_ownership_events_cursor_and_ack(tmp_path):
    app_cfg = AppSettings(sqlite_path=str(tmp_path / "api_w3.db"), rtsp_url="")
    ai_cfg = AISettings(mode="mock")
    app = create_app(app_settings=app_cfg, ai_settings=ai_cfg, fcm_sender=DummySender())

    with TestClient(app) as client:
        dev1, sec1 = _pair_device(client, app, "Phone 1")
        dev2, sec2 = _pair_device(client, app, "Phone 2")
        h1 = {"Authorization": f"Bearer {sec1}"}
        h2 = {"Authorization": f"Bearer {sec2}"}

        r_ok = client.put(
            f"/api/v1/devices/{dev1}/push",
            json={"push_kind": "fcm_token", "push_value": "fcm-token-1", "sound_enabled": True},
            headers=h1,
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["push_registered"] is True

        r_forbid = client.put(
            f"/api/v1/devices/{dev1}/push",
            json={"push_kind": "fcm_token", "push_value": "hijack", "sound_enabled": False},
            headers=h2,
        )
        assert r_forbid.status_code == 403

        assert client.put("/api/v1/camera", json={"rtsp_url": "http://192.168.1.1/v"}, headers=h1).status_code == 422
        assert client.put("/api/v1/camera", json={"rtsp_url": "file:///C:/a.mp4"}, headers=h1).status_code == 422

        r_test = client.post("/api/v1/notifications/test", headers=h1)
        assert r_test.status_code == 202
        evt_id = r_test.json()["event_id"]

        ev1 = client.get("/api/v1/events?after=0", headers=h1).json()
        assert len(ev1["events"]) == 1
        assert ev1["events"][0]["event_id"] == evt_id
        assert ev1["events"][0]["is_test"] is True
        cursor = ev1["next_cursor"]

        ev2 = client.get(f"/api/v1/events?after={cursor}", headers=h1).json()
        assert len(ev2["events"]) == 0

        ack1 = client.post(f"/api/v1/events/{evt_id}/ack", headers=h1)
        ack2 = client.post(f"/api/v1/events/{evt_id}/ack", headers=h1)
        assert ack1.status_code == 200
        assert ack2.status_code == 200
        assert ack1.json()["ack_at"] == ack2.json()["ack_at"]
        assert client.post("/api/v1/events/evt-nonexistent/ack", headers=h1).status_code == 404

        assert client.delete(f"/api/v1/devices/{dev2}", headers=h1).status_code == 403
        assert client.delete(f"/api/v1/devices/{dev2}", headers=h2).status_code == 204
        assert client.get("/api/v1/status", headers=h2).status_code == 401
