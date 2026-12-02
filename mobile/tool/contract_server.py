"""Local-only SV2 contract harness; fake camera/AI/FCM, real API/auth/SQLite/WS.

Run from repository root: python -m mobile.tool.contract_server
Never use as a production backend. No camera/model/FCM network requests are made.
"""

import asyncio
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request

from backend.alerts.events import EventService
from backend.api.routes import api_router
from backend.api.stream import stream_router
from backend.api.ws import ConnectionHub, ws_router
from backend.pairing import build_pairing_uri
from backend.storage import Storage

base = Path(__file__).resolve().parents[2]
runtime = tempfile.TemporaryDirectory(prefix="argusms-contract-")
storage = Storage(
    str(Path(runtime.name) / "contract.db"), str(base / "backend/schema.sql")
)
hub = ConnectionHub()
events = EventService(storage, on_event_created=hub.broadcast_from_thread)
frame = (base / "mobile/test/fixtures/camera.jpg").read_bytes()


class FakePipeline:
    camera_id = "living_room"

    def __init__(self):
        self.reader = self
        self.latest_jpeg = self
        self.started_at = None
        self.stop_calls = 0

    def get_camera_status(self):
        state = (
            "STOPPED"
            if self.started_at is None
            else (
                "CONNECTED"
                if time.monotonic() - self.started_at >= 0.15
                else "CONNECTING"
            )
        )
        return {
            "id": self.camera_id,
            "state": state,
            "last_frame_age_ms": 0 if state == "CONNECTED" else None,
            "reconnect_attempts": 0,
        }

    def get_ai_status(self):
        return {
            "state": "READY",
            "mode": "mock",
            "model_id": "mock-contract-v1",
            "processed_fps": 0,
            "last_inference_ms": 0,
            "warmup_remaining_samples": 0,
        }

    def switch_camera(self, new_url, camera_label=""):
        # Validate/save is done by actual SV2 route/storage. Never open this URL.
        self.started_at = time.monotonic()

    def stop_camera(self):
        self.stop_calls += 1
        self.started_at = None

    def get(self):
        return (frame, 1) if self.get_status()["state"] == "CONNECTED" else (None, 0)


pipeline = FakePipeline()


class FakeSender:
    is_configured = False
    last_send_state = "unavailable"


@asynccontextmanager
async def lifespan(app):
    hub.set_event_loop(asyncio.get_running_loop())
    yield
    runtime.cleanup()


app = FastAPI(lifespan=lifespan)
app.state.storage = storage
app.state.pipeline = pipeline
app.state.fcm_sender = FakeSender()
app.state.ws_hub = hub
app.state.event_service = events
app.include_router(api_router)
app.include_router(ws_router)
app.include_router(stream_router)


@app.get("/__test__/pair-link")
def test_pair_link(request: Request):
    code, _expiry, inst = storage.create_pairing_code()
    return {"link": build_pairing_uri(str(request.base_url).rstrip("/"), code, inst)}


@app.get("/__test__/state")
def test_state():
    return {"camera": pipeline.get_camera_status(), "stop_calls": pipeline.stop_calls}


if __name__ == "__main__":
    uvicorn.run(
        app, host="127.0.0.1", port=18761, log_level="warning", access_log=False
    )
