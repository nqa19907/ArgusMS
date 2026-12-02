from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any, Callable
from fastapi import FastAPI
from backend.alerts.events import EventService
from backend.alerts.fcm import FcmSender
from backend.alerts.outbox import OutboxWorker, PushSenderProtocol
from backend.api.routes import _SimpleRateLimiter, api_router
from backend.api.stream import stream_router
from backend.api.ws import ConnectionHub, ws_router
from backend.camera.reader import CameraReader
from backend.config import AISettings, AppSettings, load_settings
from backend.ai.interface import FallDetector
from backend.pipeline import Pipeline
from backend.storage import Storage


def create_app(
    app_settings: AppSettings | None = None,
    ai_settings: AISettings | None = None,
    fcm_sender: PushSenderProtocol | None = None,
    capture_factory: Callable[[str], Any] | None = None,
    detector: FallDetector | None = None,
    claim_rate_limit: int = 20,
) -> FastAPI:
    if app_settings is None or ai_settings is None:
        loaded_app, loaded_ai = load_settings()
        app_settings = app_settings or loaded_app
        ai_settings = ai_settings or loaded_ai

    storage = Storage(
        db_path=app_settings.sqlite_path,
        max_events_retained=app_settings.max_events_retained,
        event_retention_days=app_settings.event_retention_days,
    )
    ws_hub = ConnectionHub()
    sender = fcm_sender if fcm_sender is not None else FcmSender(ttl_seconds=app_settings.event_ttl_seconds)
    outbox_worker = OutboxWorker(storage=storage, sender=sender, poll_interval_seconds=1.0)
    event_service = EventService(
        storage=storage,
        outbox_worker=outbox_worker,
        on_ws_event=lambda payload, target_dev: ws_hub.broadcast_from_thread(payload, target_device_id=target_dev),
        ttl_seconds=app_settings.event_ttl_seconds,
    )
    reader = CameraReader(
        camera_id=app_settings.camera_id,
        rtsp_transport=app_settings.rtsp_transport,
        open_timeout_ms=app_settings.open_timeout_ms,
        read_timeout_ms=app_settings.read_timeout_ms,
        reconnect_seconds=app_settings.reconnect_seconds,
        stale_frame_seconds=app_settings.stale_frame_seconds,
        capture_factory=capture_factory,
    )
    pipeline = Pipeline(
        app_settings=app_settings,
        ai_settings=ai_settings,
        reader=reader,
        event_service=event_service,
        detector=detector,
        on_status_broadcast=lambda msg: ws_hub.broadcast_from_thread(msg),
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        ws_hub.set_loop(asyncio.get_running_loop())
        outbox_worker.start()

        saved_cam = storage.get_camera_config(app_settings.camera_id)
        initial_source = app_settings.rtsp_url
        if not initial_source and saved_cam and saved_cam.get("protected_url"):
            initial_source = str(saved_cam["protected_url"])
        pipeline.start(initial_source=initial_source)
        try:
            yield
        finally:
            pipeline.stop()
            outbox_worker.stop()

    app = FastAPI(title="FallGuard Backend", version="1.0.0", lifespan=lifespan)
    app.state.app_settings = app_settings
    app.state.ai_settings = ai_settings
    app.state.storage = storage
    app.state.ws_hub = ws_hub
    app.state.fcm_sender = sender
    app.state.outbox_worker = outbox_worker
    app.state.event_service = event_service
    app.state.pipeline = pipeline
    app.state.claim_limiter = _SimpleRateLimiter(max_requests=claim_rate_limit, window_seconds=60.0)

    app.include_router(api_router)
    app.include_router(stream_router)
    app.include_router(ws_router)
    return app


app = create_app()
