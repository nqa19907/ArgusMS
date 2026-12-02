"""Shared data contracts from docs/plan.md, sections 3.1 and 3.2.

FramePacket stays inside the backend. Only network DTOs are serialized for
clients; images and pose arrays must never be included in notifications.
Detector protocols belong in backend/ai/interface.py.
"""

from __future__ import annotations

from datetime import datetime, timezone
from dataclasses import dataclass, field
from typing import Literal

import numpy as np
from numpy.typing import NDArray


SCHEMA_VERSION = 1
ScoreKind = Literal["rule_score", "uncalibrated_model_score"]
AIState = Literal["LOADING", "WARMUP", "READY", "DEGRADED", "ERROR"]
FallState = Literal["WARMUP", "NORMAL", "SUSPECTED", "CONFIRMED", "LATCHED", "RECOVERY", "UNKNOWN"]


@dataclass(frozen=True)
class FramePacket:
    """One received frame, with identity scoped to a stream session.

    captured_mono is the backend's monotonic receive time in seconds, not
    the camera's exposure time. captured_at_utc is an ISO-8601 UTC string.
    frame_id increases within a session; reconnects must change session ID.
    image_bgr is uint8 H×W×3. Frozen fields do not freeze the NumPy buffer:
    producers and consumers must treat the shared image as read-only.
    """

    camera_id: str
    stream_session_id: str
    frame_id: int
    captured_mono: float
    captured_at_utc: str
    image_bgr: NDArray[np.uint8] = field(repr=False, compare=False)


@dataclass(frozen=True)
class FallCandidate:
    """Per-track evidence, before temporal confirmation.

    Only an assigned track ID may produce a candidate. Missing joints can
    produce valid_pose=False; this is distinct from no detections at all.
    A box without valid torso observations cannot advance confirmation or recovery.
    score is a rule/model score, not a calibrated probability of a fall.
    """

    track_id: int
    score: float
    score_kind: ScoreKind
    valid_pose: bool
    onset_observed: bool
    low_posture: bool
    reasons: tuple[str, ...] = ()
    upright: bool = field(default=False, repr=False)
    box_vertical_span: tuple[float, float] | None = field(default=None, repr=False)


@dataclass(frozen=True)
class DetectionUpdate:
    """Evidence for one processed frame; candidates=() means no candidates.

    Identity fields are copied from FramePacket. inference_ms measures this
    processing call; model_id identifies the actual model/rules in use.
    This update alone does not authorize a confirmed fall notification.
    """

    camera_id: str
    stream_session_id: str
    frame_id: int
    candidates: tuple[FallCandidate, ...]
    inference_ms: float
    model_id: str
    is_test: bool = False
    sampled: bool = field(default=True, repr=False)
    warmup_remaining_samples: int = 0
    ai_state: AIState = "READY"
    schema_version: Literal[1] = field(default=SCHEMA_VERSION, init=False)

    def to_dict(self) -> dict[str, object]:
        """JSON-safe integration payload; no frames or pose arrays."""
        from dataclasses import asdict

        payload = asdict(self)
        for internal in ("sampled", "ai_state", "warmup_remaining_samples"):
            payload.pop(internal)
        for candidate in payload["candidates"]:
            candidate.pop("upright")
            candidate.pop("box_vertical_span")
            candidate["reasons"] = list(candidate["reasons"])
        payload["candidates"] = list(payload["candidates"])
        return payload


@dataclass(frozen=True)
class FallEventDTO:
    """Confirmed-event network payload shared by REST and WebSocket.

    occurred_at is the observed onset time; confirmed_at is the time enough
    evidence was accumulated, both ISO-8601 UTC strings. The event service
    assigns and persists event_id once per episode and reuses it on retries.
    A push adapter must encode this DTO as required by its transport.
    """

    event_id: str
    episode_id: str
    installation_id: str
    camera_id: str
    stream_session_id: str
    track_id: int
    occurred_at: str
    confirmed_at: str
    score: float
    score_kind: ScoreKind
    model_id: str
    message: str
    reasons: tuple[str, ...]
    is_test: bool = False
    schema_version: Literal[1] = field(default=SCHEMA_VERSION, init=False)
    type: Literal["fall.confirmed"] = field(default="fall.confirmed", init=False)

    def to_dict(self) -> dict[str, object]:
        """Return the version-1 JSON payload without internal image/pose data."""
        return {
            "schema_version": self.schema_version,
            "type": self.type,
            "event_id": self.event_id,
            "episode_id": self.episode_id,
            "installation_id": self.installation_id,
            "camera_id": self.camera_id,
            "stream_session_id": self.stream_session_id,
            "track_id": self.track_id,
            "occurred_at": self.occurred_at,
            "confirmed_at": self.confirmed_at,
            "score": self.score,
            "score_kind": self.score_kind,
            "model_id": self.model_id,
            "message": self.message,
            "reasons": list(self.reasons),
            "is_test": self.is_test,
        }


@dataclass(frozen=True)
class StateTransition:
    state: FallState
    just_confirmed: bool
    episode_id: str
    camera_id: str
    stream_session_id: str
    track_id: int
    occurred_at_utc: str
    confirmed_at_utc: str
    score: float
    score_kind: ScoreKind
    model_id: str
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class FallEventRecord:
    cursor: int
    event_id: str
    episode_id: str
    installation_id: str
    camera_id: str
    stream_session_id: str
    track_id: int
    occurred_at: str
    confirmed_at: str
    score: float
    score_kind: str
    model_id: str
    message: str
    reasons: list[str]
    is_test: bool
    ack_at: str | None = None

    def to_dict(self) -> dict:
        return {
            "schema_version": 1,
            "type": "fall.confirmed",
            "event_id": self.event_id,
            "episode_id": self.episode_id,
            "installation_id": self.installation_id,
            "camera_id": self.camera_id,
            "stream_session_id": self.stream_session_id,
            "track_id": self.track_id,
            "occurred_at": self.occurred_at,
            "confirmed_at": self.confirmed_at,
            "score": round(self.score, 4),
            "score_kind": self.score_kind,
            "model_id": self.model_id,
            "message": self.message,
            "reasons": list(self.reasons),
            "is_test": self.is_test,
        }


class _StrEnum(str, Enum):
    def __str__(self) -> str:
        return str(self.value)


class AIState(_StrEnum):
    LOADING = "LOADING"
    WARMUP = "WARMUP"
    READY = "READY"
    DEGRADED = "DEGRADED"
    ERROR = "ERROR"


class CameraState(_StrEnum):
    STOPPED = "STOPPED"
    CONNECTING = "CONNECTING"
    CONNECTED = "CONNECTED"
    RECONNECTING = "RECONNECTING"
    ERROR = "ERROR"


ScoreKind = Literal["rule_score", "uncalibrated_model_score"]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_now_iso(dt: datetime | None = None) -> str:
    target = dt or utc_now()
    if target.tzinfo is None:
        target = target.replace(tzinfo=timezone.utc)
    return target.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc_iso(value: str) -> datetime:
    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@dataclass(frozen=True)
class PushEndpoint:
    kind: Literal["fcm_token", "fid"] = "fcm_token"
    value: str = ""


@dataclass(frozen=True)
class PushResult:
    outcome: Literal["accepted", "unregistered", "transient_error", "unavailable"]
    message_id: str | None = None
    error: str | None = None
