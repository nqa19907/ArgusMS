from __future__ import annotations

import asyncio
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import StreamingResponse
from backend.auth import DeviceContext, require_device

stream_router = APIRouter()


def _is_stream_fresh(pipeline) -> bool:
    cam_status = pipeline.get_camera_status()
    age_ms = cam_status.get("last_frame_age_ms")
    max_age_ms = int(pipeline.app_settings.stale_frame_seconds * 1000)
    return (
        cam_status["state"] == "CONNECTED"
        and age_ms is not None
        and age_ms <= max_age_ms
    )


async def mjpeg_generator(request: Request):
    pipeline = request.app.state.pipeline
    last_seq = 0
    # The encoder sets the rate. Check more often to avoid skipping frames
    # when the encoder and HTTP stream wake up at slightly different times.
    interval = min(0.05, 0.25 / pipeline.app_settings.preview_fps)
    while not await request.is_disconnected():
        if _is_stream_fresh(pipeline):
            jpeg_bytes, seq = pipeline.latest_jpeg.get()
            if jpeg_bytes is not None and seq != last_seq:
                last_seq = seq
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    + f"Content-Length: {len(jpeg_bytes)}\r\n\r\n".encode("ascii")
                    + jpeg_bytes
                    + b"\r\n"
                )
        await asyncio.sleep(interval)


@stream_router.get("/api/v1/stream.mjpeg")
async def stream_mjpeg(
    request: Request,
    _device: DeviceContext = Depends(require_device),
) -> StreamingResponse:
    return StreamingResponse(
        mjpeg_generator(request),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-store"},
    )


@stream_router.get("/api/v1/preview.jpg")
async def get_preview(
    request: Request,
    _device: DeviceContext = Depends(require_device),
) -> Response:
    pipeline = request.app.state.pipeline
    jpeg_bytes, _ = pipeline.latest_jpeg.get()
    if jpeg_bytes is None or not _is_stream_fresh(pipeline):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Frame unavailable or stale",
        )
    return Response(content=jpeg_bytes, media_type="image/jpeg")
