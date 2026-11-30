"""Confirm a fall once per track episode using valid source timestamps."""

from dataclasses import dataclass
import math
from uuid import uuid4

from backend.contracts import DetectionUpdate, FallCandidate, FallState


@dataclass(frozen=True)
class FallTransition:
    track_id: int
    state: FallState
    timestamp: float
    episode_id: str | None
    onset_timestamp: float | None
    candidate: FallCandidate | None
    onset_at_utc: str | None = None

    @property
    def just_confirmed(self) -> bool:
        return self.state == "CONFIRMED"


@dataclass
class _Episode:
    onset: float | None = None
    onset_at_utc: str | None = None
    episode_id: str | None = None
    confirmed: float | None = None
    upright_since: float | None = None
    onset_box: tuple[float, float] | None = None


class FallStateMachine:
    def __init__(self, settings=None):
        settings = settings or {}
        policy = settings.get("state_machine", {})
        for key in ("require_onset", "latch_until_recovery", "rearm_requires_recovery_and_cooldown"):
            if policy.get(key, True) is not True:
                raise ValueError(f"state_machine.{key} must be enabled")
        self.confirmation = float(settings.get("confirmation_seconds", 2))
        self.recovery = float(settings.get("recovery_seconds", 3))
        self.cooldown = float(settings.get("cooldown_seconds", 60))
        self.max_gap = float(settings.get("max_pose_gap_seconds", 0.3))
        if (not all(map(math.isfinite, (self.confirmation, self.recovery, self.cooldown, self.max_gap)))
                or min(self.confirmation, self.recovery, self.max_gap) <= 0 or self.cooldown < 0):
            raise ValueError("Invalid fall state durations")
        self.reset()

    def reset(self) -> None:
        self._session = None
        self._last_time = None
        self._last_frame = None
        self._episodes: dict[int, _Episode] = {}

    def update(
        self, update: DetectionUpdate, timestamp: float, *, captured_at_utc: str | None = None
    ) -> tuple[FallTransition, ...]:
        """Call for each sampled frame, including frames without candidates."""
        if not update.sampled:
            return ()
        if not math.isfinite(timestamp):
            raise ValueError("timestamp must be finite")
        session = update.camera_id, update.stream_session_id
        if self._session != session:
            self.reset()
            self._session = session
        if self._last_frame is not None and update.frame_id <= self._last_frame:
            return ()
        if self._last_time is not None and timestamp <= self._last_time:
            raise ValueError("timestamps must increase within a session")
        gap = self._last_time is not None and timestamp - self._last_time > self.max_gap + 1e-9
        self._last_frame, self._last_time = update.frame_id, timestamp
        candidates = {candidate.track_id: candidate for candidate in update.candidates}
        transitions = []
        for track in sorted(self._episodes.keys() | candidates.keys()):
            episode = self._episodes.setdefault(track, _Episode())
            candidate = candidates.get(track)
            box_still_low = False
            if (episode.onset is not None and episode.confirmed is None and episode.onset_box
                    and candidate and not candidate.upright and candidate.box_vertical_span):
                top, height = candidate.box_vertical_span
                onset_top, onset_height = episode.onset_box
                box_still_low = top >= onset_top - 0.1 * onset_height and height <= 1.1 * onset_height
            if gap or candidate is None or not (candidate.valid_pose or box_still_low):
                if episode.confirmed is None:
                    self._episodes.pop(track)
                episode.upright_since = None
                state = "UNKNOWN"
            elif episode.confirmed is not None:
                state = "LATCHED"
                if candidate.upright:
                    if episode.upright_since is None:
                        episode.upright_since = timestamp
                    state = "RECOVERY"
                    if (timestamp - episode.upright_since + 1e-9 >= self.recovery
                            and timestamp - episode.confirmed + 1e-9 >= self.cooldown):
                        self._episodes.pop(track)
                        state = "NORMAL"
                else:
                    episode.upright_since = None
            elif not (candidate.low_posture or box_still_low):
                self._episodes.pop(track)
                state = "NORMAL"
            elif episode.onset is not None:
                state = "SUSPECTED"
                if timestamp - episode.onset + 1e-9 >= self.confirmation:
                    state = "CONFIRMED"
                    episode.confirmed = timestamp
            elif candidate.onset_observed:
                episode.onset = timestamp
                episode.onset_box = candidate.box_vertical_span
                episode.onset_at_utc = captured_at_utc
                episode.episode_id = uuid4().hex
                state = "SUSPECTED"
            else:
                self._episodes.pop(track)
                state = "NORMAL"
            transitions.append(FallTransition(track, state, timestamp, episode.episode_id,
                                              episode.onset, candidate, episode.onset_at_utc))
        return tuple(transitions)
