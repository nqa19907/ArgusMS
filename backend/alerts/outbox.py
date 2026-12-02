from __future__ import annotations

from datetime import datetime, timedelta
import threading
from typing import Callable, Protocol
from backend.contracts import PushEndpoint, PushResult, parse_utc_iso, utc_now, utc_now_iso
from backend.storage import Storage


class PushSenderProtocol(Protocol):
    def is_configured(self) -> bool: ...
    def send_fall(
        self, endpoint: PushEndpoint, event_payload: dict, sound_enabled: bool = True
    ) -> PushResult: ...


class OutboxWorker:
    """Background worker dispatching FCM notifications with bounded retries and TTL."""

    RETRY_DELAYS_SECONDS: tuple[int, ...] = (5, 15, 30)
    MAX_ATTEMPTS: int = 3

    def __init__(
        self,
        storage: Storage,
        sender: PushSenderProtocol,
        poll_interval_seconds: float = 1.0,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self.storage = storage
        self.sender = sender
        self.poll_interval_seconds = poll_interval_seconds
        self._now_fn = now_fn or utc_now

        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._last_send_state: str = self._initial_send_state()

    def _initial_send_state(self) -> str:
        if not self.sender.is_configured():
            return "unavailable"
        return self.storage.get_last_outbox_state() or "idle"

    def start(self) -> None:
        self._stop_event.clear()
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run_loop, name="OutboxWorkerThread", daemon=True)
            self._thread.start()
        self.wake()

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self._thread = None

    def wake(self) -> None:
        self._wake_event.set()

    def get_notification_status(self) -> dict:
        configured = self.sender.is_configured()
        with self._lock:
            state = self._last_send_state if configured else "unavailable"
        return {
            "configured": configured,
            "last_send_state": state,
        }

    def _set_last_state(self, state: str) -> None:
        with self._lock:
            self._last_send_state = state

    def run_due(self, now_dt: datetime | None = None) -> int:
        """Process all currently due outbox entries once (network calls run outside DB transactions)."""
        now = now_dt or self._now_fn()
        due_rows = self.storage.fetch_due_outbox(now_dt=now, limit=20)
        processed = 0

        for row in due_rows:
            processed += 1
            outbox_id = int(row["id"])
            device_id = str(row["device_id"])
            attempts = int(row["attempts"])
            expires_at = parse_utc_iso(str(row["expires_at"]))

            if expires_at <= now:
                self.storage.mark_outbox_terminal(outbox_id, "expired", attempts, "ttl_expired", now_dt=now)
                self._set_last_state("expired")
                continue

            if not int(row["device_active"]) or not row["push_value"]:
                self.storage.mark_outbox_terminal(
                    outbox_id, "failed", attempts, "device_revoked_or_missing_endpoint", now_dt=now
                )
                continue

            endpoint = PushEndpoint(
                kind=str(row["push_kind"] or "fcm_token"),  # type: ignore[arg-type]
                value=str(row["push_value"]),
            )
            sound_enabled = bool(row["sound_enabled"])

            result = self.sender.send_fall(
                endpoint=endpoint,
                event_payload=row["payload"],
                sound_enabled=sound_enabled,
            )
            self.mark_result(
                outbox_id=outbox_id,
                device_id=device_id,
                attempts=attempts + 1,
                expires_at=expires_at,
                result=result,
                now_dt=now,
            )

        return processed

    def mark_result(
        self,
        outbox_id: int,
        device_id: str,
        attempts: int,
        expires_at: datetime,
        result: PushResult,
        now_dt: datetime | None = None,
    ) -> None:
        now = now_dt or self._now_fn()

        if result.outcome == "accepted":
            self.storage.mark_outbox_accepted(outbox_id, result.message_id, attempts, now_dt=now)
            self._set_last_state("accepted")
            return

        if result.outcome == "unregistered":
            self.storage.clear_device_push(device_id, now_dt=now)
            self.storage.mark_outbox_terminal(
                outbox_id, "failed", attempts, result.error or "endpoint_unregistered", now_dt=now
            )
            self._set_last_state("failed")
            return

        if result.outcome == "unavailable":
            self.storage.mark_outbox_terminal(
                outbox_id, "failed", attempts, result.error or "fcm_unavailable", now_dt=now
            )
            self._set_last_state("unavailable")
            return

        if attempts >= self.MAX_ATTEMPTS:
            self.storage.mark_outbox_terminal(
                outbox_id, "failed", attempts, result.error or "max_retries_exceeded", now_dt=now
            )
            self._set_last_state("failed")
            return

        delay_idx = min(attempts - 1, len(self.RETRY_DELAYS_SECONDS) - 1)
        next_dt = now + timedelta(seconds=self.RETRY_DELAYS_SECONDS[delay_idx])
        if next_dt >= expires_at:
            self.storage.mark_outbox_terminal(
                outbox_id, "expired", attempts, result.error or "retry_exceeds_ttl", now_dt=now
            )
            self._set_last_state("expired")
            return

        self.storage.mark_outbox_retry(
            outbox_id, attempts, utc_now_iso(next_dt), result.error, now_dt=now
        )
        self._set_last_state("retrying")

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.run_due()
            except Exception:
                pass
            self._wake_event.wait(timeout=self.poll_interval_seconds)
            self._wake_event.clear()
