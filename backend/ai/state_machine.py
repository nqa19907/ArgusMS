from __future__ import annotations

from dataclasses import dataclass
from backend.contracts import FallCandidate, StateTransition, utc_now_iso


@dataclass
class _TrackRecord:
    state: str = "WARMUP"
    valid_samples: int = 0
    last_mono: float | None = None
    onset_mono: float | None = None
    onset_utc: str = ""
    low_posture_elapsed: float = 0.0
    recovery_elapsed: float = 0.0
    last_confirmed_mono: float | None = None
    episode_seq: int = 0
    current_episode_id: str | None = None


class FallStateMachine:
    def __init__(
        self,
        confirmation_seconds: float = 2.0,
        recovery_seconds: float = 3.0,
        cooldown_seconds: float = 60.0,
        max_pose_gap_seconds: float = 0.3,
        warmup_samples: int = 3,
        entry_score_threshold: float = 0.6,
    ) -> None:
        self.confirmation_seconds = confirmation_seconds
        self.recovery_seconds = recovery_seconds
        self.cooldown_seconds = cooldown_seconds
        self.max_pose_gap_seconds = max_pose_gap_seconds
        self.warmup_samples = warmup_samples
        self.entry_score_threshold = entry_score_threshold
        self._tracks: dict[tuple[str, int], _TrackRecord] = {}

    def reset(self, stream_session_id: str | None = None) -> None:
        if stream_session_id is None:
            self._tracks.clear()
            return
        keys = [k for k in self._tracks if k[0] == stream_session_id]
        for k in keys:
            del self._tracks[k]

    def update(
        self,
        camera_id: str,
        stream_session_id: str,
        candidate: FallCandidate,
        captured_mono: float,
        model_id: str,
        captured_at_utc: str | None = None,
    ) -> StateTransition:
        now_utc = captured_at_utc or utc_now_iso()
        key = (stream_session_id, candidate.track_id)
        rec = self._tracks.setdefault(key, _TrackRecord())

        dt = 0.0 if rec.last_mono is None else (captured_mono - rec.last_mono)
        gap_detected = rec.last_mono is not None and dt > self.max_pose_gap_seconds
        rec.last_mono = captured_mono

        if not candidate.valid_pose or gap_detected:
            rec.state = "UNKNOWN"
            rec.valid_samples = 0
            rec.onset_mono = None
            rec.low_posture_elapsed = 0.0
            rec.recovery_elapsed = 0.0
            return StateTransition(
                just_confirmed=False,
                state="UNKNOWN",
                camera_id=camera_id,
                stream_session_id=stream_session_id,
                track_id=candidate.track_id,
                model_id=model_id,
            )

        if rec.state in ("UNKNOWN", "WARMUP"):
            rec.valid_samples += 1
            if rec.valid_samples >= self.warmup_samples and not candidate.low_posture:
                rec.state = "NORMAL"
            else:
                rec.state = "WARMUP"
            return StateTransition(
                just_confirmed=False,
                state=rec.state,
                camera_id=camera_id,
                stream_session_id=stream_session_id,
                track_id=candidate.track_id,
                model_id=model_id,
            )

        if rec.state == "NORMAL":
            cooldown_ok = (
                rec.last_confirmed_mono is None
                or (captured_mono - rec.last_confirmed_mono) >= self.cooldown_seconds
            )
            if cooldown_ok and candidate.onset_observed and candidate.score >= self.entry_score_threshold:
                rec.state = "SUSPECTED"
                rec.onset_mono = captured_mono
                rec.onset_utc = now_utc
                rec.low_posture_elapsed = 0.0
            return StateTransition(
                just_confirmed=False,
                state=rec.state,
                camera_id=camera_id,
                stream_session_id=stream_session_id,
                track_id=candidate.track_id,
                model_id=model_id,
            )

        if rec.state == "SUSPECTED":
            if candidate.low_posture:
                rec.low_posture_elapsed += max(dt, 0.0)
                if rec.low_posture_elapsed >= self.confirmation_seconds:
                    rec.episode_seq += 1
                    rec.current_episode_id = (
                        f"ep-{stream_session_id}-track{candidate.track_id}-{rec.episode_seq:03d}"
                    )
                    rec.last_confirmed_mono = captured_mono
                    rec.state = "LATCHED"
                    rec.recovery_elapsed = 0.0
                    return StateTransition(
                        just_confirmed=True,
                        state="CONFIRMED",
                        episode_id=rec.current_episode_id,
                        camera_id=camera_id,
                        stream_session_id=stream_session_id,
                        track_id=candidate.track_id,
                        occurred_at=rec.onset_utc or now_utc,
                        confirmed_at=now_utc,
                        score=float(candidate.score),
                        score_kind=candidate.score_kind,
                        model_id=model_id,
                        reasons=candidate.reasons,
                    )
            else:
                rec.state = "NORMAL"
                rec.onset_mono = None
                rec.low_posture_elapsed = 0.0
            return StateTransition(
                just_confirmed=False,
                state=rec.state,
                camera_id=camera_id,
                stream_session_id=stream_session_id,
                track_id=candidate.track_id,
                model_id=model_id,
            )

        if rec.state == "LATCHED":
            if not candidate.low_posture:
                rec.recovery_elapsed += max(dt, 0.0)
                if rec.recovery_elapsed >= self.recovery_seconds:
                    rec.state = "RECOVERY"
            else:
                rec.recovery_elapsed = 0.0
            return StateTransition(
                just_confirmed=False,
                state=rec.state,
                episode_id=rec.current_episode_id,
                camera_id=camera_id,
                stream_session_id=stream_session_id,
                track_id=candidate.track_id,
                model_id=model_id,
            )

        if rec.state == "RECOVERY":
            if candidate.low_posture:
                rec.state = "LATCHED"
                rec.recovery_elapsed = 0.0
            else:
                cooldown_ok = (
                    rec.last_confirmed_mono is None
                    or (captured_mono - rec.last_confirmed_mono) >= self.cooldown_seconds
                )
                if cooldown_ok:
                    rec.state = "NORMAL"
                    rec.current_episode_id = None
            return StateTransition(
                just_confirmed=False,
                state=rec.state,
                camera_id=camera_id,
                stream_session_id=stream_session_id,
                track_id=candidate.track_id,
                model_id=model_id,
            )

        return StateTransition(just_confirmed=False, state=rec.state, camera_id=camera_id)
