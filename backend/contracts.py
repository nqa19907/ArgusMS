from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Literal, Protocol
import numpy as np

SCHEMA_VERSION = 1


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
class FramePacket:
    camera_id: str
    stream_session_id: str
    frame_id: int
    captured_mono: float
    captured_at_utc: str
    image_bgr: np.ndarray


@dataclass(frozen=True)
class FallCandidate:
    track_id: int
    score: float
    score_kind: ScoreKind
    valid_pose: bool
    onset_observed: bool
    low_posture: bool
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class DetectionUpdate:
    camera_id: str
    stream_session_id: str
    frame_id: int
    candidates: tuple[FallCandidate, ...]
    inference_ms: float
    model_id: str
    warmup_remaining_samples: int = 0
    ai_state: AIState = AIState.READY


@dataclass(frozen=True)
class StateTransition:
    just_confirmed: bool
    state: Literal["WARMUP", "NORMAL", "SUSPECTED", "CONFIRMED", "LATCHED", "RECOVERY", "UNKNOWN"]
    episode_id: str | None = None
    camera_id: str = ""
    stream_session_id: str = ""
    track_id: int = -1
    occurred_at: str = ""
    confirmed_at: str = ""
    score: float = 0.0
    score_kind: ScoreKind = "rule_score"
    model_id: str = ""
    reasons: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class PushEndpoint:
    kind: Literal["fcm_token", "fid"] = "fcm_token"
    value: str = ""


@dataclass(frozen=True)
class PushResult:
    outcome: Literal["accepted", "unregistered", "transient_error", "unavailable"]
    message_id: str | None = None
    error: str | None = None


class FallDetector(Protocol):
    def process(self, packet: FramePacket) -> DetectionUpdate: ...
    def reset(self, stream_session_id: str) -> None: ...
    def close(self) -> None: ...


class SequenceScorer(Protocol):
    def score(self, window: np.ndarray, validity: np.ndarray) -> float: ...

@dataclass(frozen=True)
class DetectionUpdate:
    camera_id: str
    stream_session_id: str
    frame_id: int
    candidates: tuple[FallCandidate, ...]
    inference_ms: float
    model_id: str
    warmup_remaining_samples: int = 0
    ai_state: AIState = AIState.READY
    sampled: bool = True