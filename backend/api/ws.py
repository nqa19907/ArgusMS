from __future__ import annotations

import asyncio
from dataclasses import dataclass
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status
from backend.auth import extract_bearer_token, verify_device_secret

ws_router = APIRouter()


@dataclass
class _ClientConn:
    websocket: WebSocket
    device_id: str
    installation_id: str


class ConnectionHub:
    def __init__(self) -> None:
        self._clients: list[_ClientConn] = []
        self._lock = asyncio.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def connect(self, websocket: WebSocket, device_id: str, installation_id: str) -> None:
        await websocket.accept()
        async with self._lock:
            self._clients.append(_ClientConn(websocket, device_id, installation_id))

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._clients = [c for c in self._clients if c.websocket is not websocket]

    async def disconnect_device(self, device_id: str) -> None:
        async with self._lock:
            targets = [c for c in self._clients if c.device_id == device_id]
            self._clients = [c for c in self._clients if c.device_id != device_id]
        for client in targets:
            try:
                await client.websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            except Exception:
                pass

    async def broadcast(self, message: dict, target_device_id: str | None = None) -> None:
        async with self._lock:
            snapshot = list(self._clients)
        stale: list[WebSocket] = []
        for client in snapshot:
            if target_device_id is not None and client.device_id != target_device_id:
                continue
            try:
                await client.websocket.send_json(message)
            except Exception:
                stale.append(client.websocket)
        for ws in stale:
            await self.disconnect(ws)

    def broadcast_from_thread(self, message: dict, target_device_id: str | None = None) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            asyncio.run_coroutine_threadsafe(
                self.broadcast(message, target_device_id=target_device_id), loop
            )
        except RuntimeError:
            pass


@ws_router.websocket("/api/v1/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    storage = websocket.app.state.storage
    hub: ConnectionHub = websocket.app.state.ws_hub

    token = extract_bearer_token(websocket.headers.get("authorization"))
    ctx = verify_device_secret(storage, token)
    if ctx is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await hub.connect(websocket, ctx.device_id, ctx.installation_id)
    try:
        while True:
            text = await websocket.receive_text()
            if text.strip().lower() == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    finally:
        await hub.disconnect(websocket)
