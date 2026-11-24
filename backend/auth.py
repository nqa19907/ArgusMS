from __future__ import annotations

from dataclasses import dataclass
from fastapi import HTTPException, Request, status
from backend.storage import Storage


@dataclass(frozen=True)
class DeviceContext:
    device_id: str
    installation_id: str
    client_label: str
    sound_enabled: bool


def extract_bearer_token(auth_header: str | None) -> str | None:
    if not auth_header:
        return None
    parts = auth_header.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token if token else None


def verify_device_secret(storage: Storage, raw_secret: str | None) -> DeviceContext | None:
    if not raw_secret:
        return None
    row = storage.verify_device_secret(raw_secret)
    if row is None:
        return None
    return DeviceContext(
        device_id=str(row["device_id"]),
        installation_id=storage.get_installation_id(),
        client_label=str(row["client_label"]),
        sound_enabled=bool(row["sound_enabled"]),
    )


def require_device(request: Request) -> DeviceContext:
    storage: Storage = request.app.state.storage
    token = extract_bearer_token(request.headers.get("Authorization"))
    ctx = verify_device_secret(storage, token)
    if ctx is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked device secret",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return ctx
