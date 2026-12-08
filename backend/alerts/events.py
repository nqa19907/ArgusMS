from __future__ import annotations

from datetime import datetime
from typing import Callable
import uuid
from backend.alerts.outbox import OutboxWorker
from backend.contracts import SCHEMA_VERSION, StateTransition, utc_now, utc_now_iso
from backend.storage import Storage


class EventService:
    """Creates durable, idempotent fall events, fans out via WS after commit, and wakes Outbox."""

    def __init__(
        self,
        storage: Storage,
        outbox_worker: OutboxWorker | None = None,
        on_ws_event: Callable[[dict, str | None], None] | None = None,
        ttl_seconds: int = 60,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self.storage = storage
        self.outbox_worker = outbox_worker
        self._on_ws_event = on_ws_event
        self.ttl_seconds = ttl_seconds
        self._now_fn = now_fn or utc_now

    def create_once(self, transition: StateTransition) -> tuple[dict, bool]:
        if not transition.episode_id:
            raise ValueError("StateTransition must include a non-empty episode_id")

        now = self._now_fn()
        now_iso = utc_now_iso(now)
        event_id = f"evt-{uuid.uuid4()}"
        installation_id = self.storage.get_installation_id()

        payload = {
            "schema_version": SCHEMA_VERSION,
            "type": "fall.confirmed",
            "event_id": event_id,
            "episode_id": transition.episode_id,
            "installation_id": installation_id,
            "camera_id": transition.camera_id or "living_room",
            "stream_session_id": transition.stream_session_id,
            "track_id": int(transition.track_id),
            "occurred_at": transition.occurred_at_utc or now_iso,
            "confirmed_at": transition.confirmed_at_utc or now_iso,
            "score": round(float(transition.score), 4),
            "score_kind": transition.score_kind,
            "model_id": transition.model_id or "pose-rules-v1",
            "message": "Phát hiện diễn biến nghi ngã. Vui lòng kiểm tra người được theo dõi.",
            "reasons": list(transition.reasons),
            "is_test": False,
        }

        record, created = self.storage.save_event_once(
            event_id=event_id,
            episode_id=transition.episode_id,
            camera_id=payload["camera_id"],
            payload=payload,
            is_test=False,
            target_device_id=None,
            ttl_seconds=self.ttl_seconds,
            now_dt=now,
        )

        if created:
            if self._on_ws_event is not None:
                try:
                    self._on_ws_event(record["payload"], None)
                except Exception:
                    pass
            if self.outbox_worker is not None:
                self.outbox_worker.wake()

        return record, created

    def create_test_event(self, device_id: str, camera_id: str = "living_room") -> dict:
        now = self._now_fn()
        now_iso = utc_now_iso(now)
        event_id = f"evt-{uuid.uuid4()}"
        episode_id = f"ep-test-{uuid.uuid4().hex[:12]}"
        installation_id = self.storage.get_installation_id()

        payload = {
            "schema_version": SCHEMA_VERSION,
            "type": "fall.confirmed",
            "event_id": event_id,
            "episode_id": episode_id,
            "installation_id": installation_id,
            "camera_id": camera_id,
            "stream_session_id": "test",
            "track_id": 0,
            "occurred_at": now_iso,
            "confirmed_at": now_iso,
            "score": 1.0,
            "score_kind": "rule_score",
            "model_id": "notification-test",
            "message": "Thông báo thử FallGuard. Đây không phải cảnh báo ngã thật.",
            "reasons": ["manual_test"],
            "is_test": True,
        }

        record, _ = self.storage.save_event_once(
            event_id=event_id,
            episode_id=episode_id,
            camera_id=camera_id,
            payload=payload,
            is_test=True,
            target_device_id=device_id,
            ttl_seconds=self.ttl_seconds,
            now_dt=now,
        )

        if self._on_ws_event is not None:
            try:
                self._on_ws_event(record["payload"], device_id)
            except Exception:
                pass
        if self.outbox_worker is not None:
            self.outbox_worker.wake()

        return record

    def acknowledge(self, event_id: str) -> dict | None:
        return self.storage.ack_event(event_id, now_dt=self._now_fn())

    def list_events(self, after_cursor: int = 0, limit: int = 50) -> dict:
        items, next_cursor = self.storage.list_events(after_cursor=after_cursor, limit=limit)
        formatted = []
        for item in items:
            entry = dict(item["payload"])
            entry["cursor"] = item["cursor"]
            entry["ack_at"] = item["ack_at"]
            formatted.append(entry)
        return {
            "schema_version": SCHEMA_VERSION,
            "events": formatted,
            "next_cursor": next_cursor,
        }
