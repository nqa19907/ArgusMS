from __future__ import annotations

from datetime import datetime, timedelta, timezone
from firebase_admin import messaging

from backend.alerts.events import EventService
from backend.alerts.fcm import FcmSender
from backend.alerts.outbox import OutboxWorker
from backend.contracts import PushEndpoint, PushResult, StateTransition, utc_now_iso
from backend.storage import Storage


class FakeClock:
    def __init__(self, start: datetime | None = None) -> None:
        self.current = start or datetime(2026, 11, 24, 8, 0, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.current

    def advance(self, seconds: int) -> None:
        self.current += timedelta(seconds=seconds)


class FakeSender:
    def __init__(self, outcomes: list[PushResult], configured: bool = True) -> None:
        self.outcomes = list(outcomes)
        self.configured = configured
        self.calls: list[tuple[str, str, bool]] = []

    def is_configured(self) -> bool:
        return self.configured

    def send_fall(self, endpoint: PushEndpoint, event_payload: dict, sound_enabled: bool = True) -> PushResult:
        self.calls.append((endpoint.value, event_payload["event_id"], sound_enabled))
        if self.outcomes:
            return self.outcomes.pop(0)
        return PushResult(outcome="accepted", message_id="msg-default")


def _setup_paired_device(storage: Storage, token: str = "tok-1", sound: bool = True) -> str:
    code, _, inst = storage.create_pairing_code(120)
    dev_id, _, _ = storage.claim_code(code, inst, "Caregiver Phone")
    storage.update_device_push(dev_id, "fcm_token", token, sound)
    return dev_id


def _make_transition(episode_id: str = "ep-sess1-track1-001") -> StateTransition:
    return StateTransition(
        just_confirmed=True,
        state="CONFIRMED",
        episode_id=episode_id,
        camera_id="living_room",
        stream_session_id="sess1",
        track_id=1,
        occurred_at_utc="2026-11-24T08:00:00Z",
        confirmed_at_utc="2026-11-24T08:00:02Z",
        score=0.88,
        score_kind="rule_score",
        model_id="pose-rules-v1",
        reasons=("rapid_descent", "low_posture_sustained"),
    )


def test_same_episode_creates_exactly_one_event_and_outbox(tmp_path):
    clock = FakeClock()
    storage = Storage(tmp_path / "alerts_once.db")
    _setup_paired_device(storage, "tok-a")
    ws_sent: list[dict] = []

    svc = EventService(storage, on_ws_event=lambda payload, _dev: ws_sent.append(payload), now_fn=clock)
    tr = _make_transition("ep-dup-001")

    rec1, created1 = svc.create_once(tr)
    rec2, created2 = svc.create_once(tr)

    assert created1 is True
    assert created2 is False
    assert rec1["event_id"] == rec2["event_id"]
    assert len(ws_sent) == 1
    assert len(storage.list_outbox(rec1["event_id"])) == 1


def test_accepted_outbox_never_retries_even_after_restart(tmp_path):
    clock = FakeClock()
    storage = Storage(tmp_path / "alerts_acc.db")
    _setup_paired_device(storage, "tok-acc")

    sender = FakeSender([PushResult(outcome="accepted", message_id="fcm-123")])
    worker = OutboxWorker(storage, sender, now_fn=clock)
    svc = EventService(storage, outbox_worker=None, now_fn=clock)

    rec, _ = svc.create_once(_make_transition("ep-acc-001"))
    assert worker.run_due() == 1
    assert len(sender.calls) == 1
    assert storage.list_outbox(rec["event_id"])[0]["state"] == "accepted"

    worker_restarted = OutboxWorker(storage, sender, now_fn=clock)
    clock.advance(10)
    assert worker_restarted.run_due() == 0
    assert len(sender.calls) == 1


def test_retry_backoff_and_max_attempts_and_ttl(tmp_path):
    clock = FakeClock()
    storage = Storage(tmp_path / "alerts_retry.db")
    _setup_paired_device(storage, "tok-retry")

    sender = FakeSender([
        PushResult(outcome="transient_error", error="timeout-1"),
        PushResult(outcome="transient_error", error="timeout-2"),
        PushResult(outcome="transient_error", error="timeout-3"),
    ])
    worker = OutboxWorker(storage, sender, now_fn=clock)
    svc = EventService(storage, ttl_seconds=60, now_fn=clock)

    rec, _ = svc.create_once(_make_transition("ep-retry-001"))

    assert worker.run_due() == 1
    assert storage.list_outbox(rec["event_id"])[0]["state"] == "pending"

    clock.advance(3)
    assert worker.run_due() == 0

    clock.advance(2)
    assert worker.run_due() == 1

    clock.advance(15)
    assert worker.run_due() == 1
    row = storage.list_outbox(rec["event_id"])[0]
    assert row["state"] == "failed"
    assert row["attempts"] == 3

    rec_exp, _ = svc.create_once(_make_transition("ep-exp-001"))
    clock.advance(65)
    assert worker.run_due() == 0
    assert storage.list_outbox(rec_exp["event_id"])[0]["state"] == "expired"
    assert len(sender.calls) == 3


def test_unregistered_clears_push_endpoint_without_revoking_device(tmp_path):
    clock = FakeClock()
    storage = Storage(tmp_path / "alerts_unreg.db")
    dev_id = _setup_paired_device(storage, "tok-old")

    sender = FakeSender([PushResult(outcome="unregistered", error="NotRegistered")])
    worker = OutboxWorker(storage, sender, now_fn=clock)
    svc = EventService(storage, now_fn=clock)

    rec, _ = svc.create_once(_make_transition("ep-unreg-001"))
    assert worker.run_due() == 1

    row = storage.list_outbox(rec["event_id"])[0]
    assert row["state"] == "failed"

    dev = storage.get_device(dev_id)
    assert dev is not None
    assert dev["active"] == 1
    assert dev["push_value"] is None


def test_revoked_device_and_unavailable_credentials(tmp_path):
    clock = FakeClock()
    storage = Storage(tmp_path / "alerts_rev.db")
    dev_id = _setup_paired_device(storage, "tok-rev")

    sender = FakeSender([PushResult(outcome="unavailable", error="bad cred")], configured=False)
    worker = OutboxWorker(storage, sender, now_fn=clock)
    svc = EventService(storage, now_fn=clock)

    rec, _ = svc.create_once(_make_transition("ep-rev-001"))
    storage.revoke_device(dev_id, now_dt=clock())
    assert worker.run_due() == 0
    assert len(sender.calls) == 0
    assert storage.list_outbox(rec["event_id"])[0]["state"] == "failed"

    _setup_paired_device(storage, "tok-unavail")
    rec2, _ = svc.create_once(_make_transition("ep-unavail-001"))
    assert worker.run_due() == 1
    assert storage.list_outbox(rec2["event_id"])[0]["state"] == "failed"
    assert worker.get_notification_status()["last_send_state"] == "unavailable"


def test_android_fall_push_uses_alarm_or_silent_channel(monkeypatch):
    sender = FcmSender()
    monkeypatch.setattr(sender, "_ensure_initialized", lambda: (True, None))
    messages = []

    def capture(message, app=None):
        messages.append(message)
        return "msg-test"

    monkeypatch.setattr(messaging, "send", capture)
    endpoint = PushEndpoint(kind="fcm_token", value="fixture-token")
    event = {
        "event_id": "evt-test",
        "installation_id": "installation-test",
        "camera_id": "living_room",
        "confirmed_at": utc_now_iso(),
    }

    for sound_enabled in (True, False):
        res = sender.send_fall(endpoint=endpoint, event_payload=event, sound_enabled=sound_enabled)
        assert res.outcome == "accepted"

    audible, silent = [message.android.notification for message in messages]
    assert (audible.channel_id, audible.sound) == ("fall_alerts_v2", "fall_alarm")
    assert (silent.channel_id, silent.sound) == ("fall_silent_v1", None)
    assert audible.tag == silent.tag == event["event_id"]