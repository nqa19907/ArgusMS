from __future__ import annotations

from datetime import timedelta
import os
from pathlib import Path
import threading
import uuid
from backend.contracts import PushEndpoint, PushResult, SCHEMA_VERSION, utc_now_iso


class FcmSender:
    """Firebase Admin SDK sender for FallGuard alerts (backend-only credentials)."""

    def __init__(self, credentials_path: str | None = None, ttl_seconds: int = 60) -> None:
        self._explicit_cred_path = credentials_path
        self.ttl_seconds = ttl_seconds
        self._init_lock = threading.Lock()
        self._app = None
        self._init_error: str | None = None

    def _resolve_credentials_path(self) -> str | None:
        path = self._explicit_cred_path or os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
        if not path:
            return None
        return path.strip()

    def is_configured(self) -> bool:
        path = self._resolve_credentials_path()
        return bool(path and Path(path).is_file())

    def _ensure_initialized(self) -> tuple[bool, str | None]:
        if self._app is not None:
            return True, None
        with self._init_lock:
            if self._app is not None:
                return True, None
            cred_path = self._resolve_credentials_path()
            if not cred_path or not Path(cred_path).is_file():
                self._init_error = "Firebase credentials not configured"
                return False, self._init_error
            try:
                import firebase_admin
                from firebase_admin import credentials

                if firebase_admin._apps:
                    self._app = firebase_admin.get_app()
                else:
                    cred = credentials.Certificate(cred_path)
                    self._app = firebase_admin.initialize_app(cred)
                self._init_error = None
                return True, None
            except Exception as exc:
                self._init_error = f"Firebase init failed: {exc}"
                return False, self._init_error

    def send_fall(
        self,
        endpoint: PushEndpoint,
        event_payload: dict,
        sound_enabled: bool = True,
    ) -> PushResult:
        if not endpoint.value:
            return PushResult(outcome="unregistered", error="Empty push endpoint")

        ok, err = self._ensure_initialized()
        if not ok:
            return PushResult(outcome="unavailable", error=err)

        try:
            from firebase_admin import messaging

            is_test = bool(event_payload.get("is_test", False))
            event_id = str(event_payload.get("event_id", ""))
            installation_id = str(event_payload.get("installation_id", ""))
            camera_id = str(event_payload.get("camera_id", "living_room"))
            confirmed_at = str(event_payload.get("confirmed_at", utc_now_iso()))
            event_type = str(event_payload.get("type", "fall.confirmed"))
            schema_ver = str(event_payload.get("schema_version", SCHEMA_VERSION))

            title = "Thông báo thử FallGuard" if is_test else "Cảnh báo giám sát"
            body = (
                "Đây là thông báo thử từ máy chủ FallGuard."
                if is_test
                else "Có sự kiện nghi ngã cần kiểm tra. Mở ứng dụng để xem."
            )
            # Earlier Android clients already created fall_alerts_v1 with default sound.
            channel_id = "fall_alerts_v2" if sound_enabled else "fall_silent_v1"

            message = messaging.Message(
                token=endpoint.value,
                notification=messaging.Notification(title=title, body=body),
                data={
                    "event_id": event_id,
                    "installation_id": installation_id,
                    "camera_id": camera_id,
                    "schema_version": schema_ver,
                    "type": event_type,
                    "confirmed_at": confirmed_at,
                    "is_test": str(is_test).lower(),
                    "click_action": "FLUTTER_NOTIFICATION_CLICK",
                },
                android=messaging.AndroidConfig(
                    priority="high",
                    ttl=timedelta(seconds=self.ttl_seconds),
                    notification=messaging.AndroidNotification(
                        channel_id=channel_id,
                        sound="fall_alarm" if sound_enabled else None,
                        tag=event_id,
                        visibility="public",
                        click_action="FLUTTER_NOTIFICATION_CLICK",
                    ),
                ),
            )
            message_id = messaging.send(message, app=self._app)
            return PushResult(outcome="accepted", message_id=str(message_id))
        except Exception as exc:
            return self._classify_exception(exc)

    def send_test(
        self,
        endpoint: PushEndpoint,
        installation_id: str,
        camera_id: str = "living_room",
        sound_enabled: bool = True,
        event_id: str | None = None,
    ) -> PushResult:
        payload = {
            "schema_version": SCHEMA_VERSION,
            "type": "fall.confirmed",
            "event_id": event_id or f"evt-test-{uuid.uuid4()}",
            "installation_id": installation_id,
            "camera_id": camera_id,
            "confirmed_at": utc_now_iso(),
            "is_test": True,
        }
        return self.send_fall(endpoint=endpoint, event_payload=payload, sound_enabled=sound_enabled)

    @staticmethod
    def _classify_exception(exc: Exception) -> PushResult:
        name = type(exc).__name__
        msg = str(exc)
        low = msg.lower()

        if (
            name in ("UnregisteredError", "SenderIdMismatchError")
            or "not a valid fcm registration token" in low
            or "requested entity was not found" in low
        ):
            return PushResult(outcome="unregistered", error=msg)
        if name in ("ThirdPartyAuthError", "PermissionDeniedError") or ("permission" in low and "denied" in low):
            return PushResult(outcome="unavailable", error=msg)
        return PushResult(outcome="transient_error", error=msg)