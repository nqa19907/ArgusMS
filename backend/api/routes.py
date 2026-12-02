from __future__ import annotations

from collections import deque
import threading
import time
from typing import Literal
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from backend.auth import DeviceContext, require_device
from backend.camera.reader import validate_rtsp_url
from backend.contracts import SCHEMA_VERSION
from backend.storage import PairingError

api_router = APIRouter()


class _SimpleRateLimiter:
    def __init__(self, max_requests: int = 10, window_seconds: float = 60.0) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._hits.setdefault(key, deque())
            while q and (now - q[0]) > self.window_seconds:
                q.popleft()
            if len(q) >= self.max_requests:
                return False
            q.append(now)
            return True


class ClaimRequest(BaseModel):
    pairing_code: str = Field(..., min_length=1, max_length=256)
    expected_installation_id: str = Field(..., min_length=1, max_length=128)
    client_label: str = Field(default="", max_length=80)


class CameraConfigRequest(BaseModel):
    rtsp_url: str = Field(..., min_length=1, max_length=512)
    label: str = Field(default="", max_length=128)
    username: str | None = Field(default=None, max_length=128)
    password: str | None = Field(default=None, max_length=128)


class PushUpdateRequest(BaseModel):
    push_kind: Literal["fcm", "fcm_token", "fid"] = "fcm_token"
    push_value: str | None = Field(default=None, max_length=512)
    sound_enabled: bool = True


@api_router.get("/health")
def health() -> dict:
    return {"status": "alive", "schema_version": SCHEMA_VERSION}


@api_router.post("/api/v1/pairing/claim", status_code=status.HTTP_201_CREATED)
def claim_pairing(payload: ClaimRequest, request: Request) -> dict:
    limiter: _SimpleRateLimiter = request.app.state.claim_limiter
    client_ip = request.client.host if request.client else "unknown"
    if not limiter.allow(client_ip):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many pairing attempts")

    storage = request.app.state.storage
    try:
        device_id, device_secret, inst_id = storage.claim_code(
            pairing_code=payload.pairing_code,
            expected_installation_id=payload.expected_installation_id,
            client_label=payload.client_label,
        )
    except PairingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    return {
        "schema_version": SCHEMA_VERSION,
        "device_id": device_id,
        "device_secret": device_secret,
        "installation_id": inst_id,
    }


@api_router.get("/api/v1/status")
def get_status(
    request: Request,
    device: DeviceContext = Depends(require_device),
) -> dict:
    pipeline = request.app.state.pipeline
    outbox_worker = request.app.state.outbox_worker
    return {
        "schema_version": SCHEMA_VERSION,
        "installation_id": device.installation_id,
        "camera": pipeline.get_camera_status(),
        "ai": pipeline.get_ai_status(),
        "notifications": outbox_worker.get_notification_status(),
    }


@api_router.put("/api/v1/camera", status_code=status.HTTP_202_ACCEPTED)
def set_camera(
    payload: CameraConfigRequest,
    request: Request,
    _device: DeviceContext = Depends(require_device),
) -> dict:
    try:
        normalized_url = validate_rtsp_url(
            payload.rtsp_url,
            username=payload.username,
            password=payload.password,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    storage = request.app.state.storage
    pipeline = request.app.state.pipeline
    storage.save_camera_config(
        camera_id=pipeline.reader.camera_id,
        source="rtsp",
        protected_url=normalized_url,
        label=payload.label,
    )
    pipeline.switch_camera(normalized_url, camera_label=payload.label)
    return {
        "schema_version": SCHEMA_VERSION,
        "state": "CONNECTING",
        "request_id": f"req-{uuid.uuid4().hex[:8]}",
    }


@api_router.post("/api/v1/camera/stop", status_code=status.HTTP_202_ACCEPTED)
def stop_camera(
    request: Request,
    _device: DeviceContext = Depends(require_device),
) -> dict:
    pipeline = request.app.state.pipeline
    pipeline.stop_camera()
    return {"schema_version": SCHEMA_VERSION, "state": "STOPPED"}


@api_router.get("/api/v1/events")
def list_events(
    request: Request,
    after: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    _device: DeviceContext = Depends(require_device),
) -> dict:
    event_service = request.app.state.event_service
    return event_service.list_events(after_cursor=after, limit=limit)


@api_router.post("/api/v1/events/{event_id}/ack")
def ack_event(
    event_id: str,
    request: Request,
    _device: DeviceContext = Depends(require_device),
) -> dict:
    event_service = request.app.state.event_service
    record = event_service.acknowledge(event_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    return {
        "schema_version": SCHEMA_VERSION,
        "event_id": record["event_id"],
        "acknowledged": True,
        "ack_at": record["ack_at"],
    }


@api_router.put("/api/v1/devices/{device_id}/push")
def update_device_push(
    device_id: str,
    payload: PushUpdateRequest,
    request: Request,
    device: DeviceContext = Depends(require_device),
) -> dict:
    if device.device_id != device_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot modify push registration for another device",
        )
    storage = request.app.state.storage
    ok = storage.update_device_push(
        device_id=device_id,
        push_kind="fcm_token" if payload.push_kind == "fcm" else payload.push_kind,
        push_value=payload.push_value,
        sound_enabled=payload.sound_enabled,
    )
    if not ok:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    return {
        "schema_version": SCHEMA_VERSION,
        "device_id": device_id,
        "updated": True,
        "push_registered": bool(payload.push_value and payload.push_value.strip()),
        "sound_enabled": payload.sound_enabled,
    }


@api_router.delete("/api/v1/devices/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_device(
    device_id: str,
    request: Request,
    device: DeviceContext = Depends(require_device),
) -> Response:
    if device.device_id != device_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot revoke another device",
        )
    storage = request.app.state.storage
    ws_hub = request.app.state.ws_hub
    storage.revoke_device(device_id)
    await ws_hub.disconnect_device(device_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@api_router.post("/api/v1/notifications/test", status_code=status.HTTP_202_ACCEPTED)
def send_test_notification(
    request: Request,
    device: DeviceContext = Depends(require_device),
) -> dict:
    event_service = request.app.state.event_service
    pipeline = request.app.state.pipeline
    record = event_service.create_test_event(
        device_id=device.device_id,
        camera_id=pipeline.reader.camera_id,
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "event_id": record["event_id"],
        "is_test": True,
    }
