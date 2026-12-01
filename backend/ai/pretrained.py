"""Score a standing-to-low transition in a timestamped pose window."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
import math
from time import perf_counter

import numpy as np

from backend.ai.buffer import PoseBuffer, PoseWindow
from backend.ai.features import (
    InvalidPoseWindow, extract_kinematics, feature_validity, from_pose_window, normalize_window,
)
from backend.contracts import AIState, DetectionUpdate, FallCandidate, FramePacket


BUFFER_KEYS = ("sample_hz", "window_samples", "max_pose_gap_seconds", "min_valid_window_fraction")


class RuleScorer:
    def __init__(self, settings: Mapping):
        thresholds = settings.get("thresholds", {})
        self.angle = float(thresholds.get("torso_angle_degrees", 60))
        self.ratio = float(thresholds.get("bbox_aspect_ratio", 1.1))
        self.velocity = float(thresholds.get("hip_descent_velocity", 0.7))
        self.onset_seconds = float(thresholds.get("onset_max_seconds", 1))
        self.min_history_seconds = float(thresholds.get("min_onset_history_seconds", 0.5))
        self.minimum = thresholds.get("min_candidate_evidence", 2)
        self.min_hip_drop = float(thresholds.get("min_hip_drop_fraction", 0.12))
        self.min_box_top_drop = float(thresholds.get("box_drop_min_top_fraction", 0.25))
        self.max_box_height = float(thresholds.get("box_drop_max_height_fraction", 0.80))
        self.box_top_velocity = float(thresholds.get("box_top_descent_velocity", 0.55))
        self.confidence = settings.get("keypoint_confidence", 0.5)
        self.max_gap = settings.get("max_pose_gap_seconds", 0.3)
        if (not np.isfinite([self.angle, self.ratio, self.velocity, self.onset_seconds,
                             self.min_history_seconds, self.box_top_velocity]).all()
                or not 0 < self.angle < 90 or min(self.ratio, self.velocity, self.onset_seconds) <= 0
                or min(self.min_history_seconds, self.box_top_velocity) <= 0
                or self.minimum not in (1, 2, 3)
                or any(not 0 < fraction < 1 for fraction in (
                    self.min_hip_drop, self.min_box_top_drop, self.max_box_height
                ))):
            raise ValueError("Invalid fall rule thresholds")

    def score(self, window: PoseWindow) -> FallCandidate | None:
        if not window.samples:
            return None
        sample = window.samples[-1]
        span = None
        if sample.pose is not None:
            left, top, right, bottom = sample.pose.bbox_xyxy
            height = bottom - top
            if (np.isfinite(sample.pose.bbox_xyxy).all() and height > 0
                    and right - left > self.ratio * height):
                span = (float(top / sample.image_height), float(height / sample.image_height))
        box_only = (FallCandidate(window.track_id, 0, "rule_score", False, False, False,
                                  box_vertical_span=span) if span is not None else None)
        if not window.ready:
            # The fixed feature cache keeps the full window. Onset only needs a
            # short, observed transition on this track, even during warmup.
            count = min(window.expected_samples, math.ceil(self.min_history_seconds * window.sample_hz) + 1)
            history = max(count, math.ceil(self.onset_seconds * window.sample_hz) + 1)
            window = replace(window, samples=window.samples[-history:], expected_samples=count)
        if not window.ready or len(window.samples) < 2:
            return box_only
        samples = from_pose_window(window)
        try:
            normalized = normalize_window(
                samples, confidence_threshold=self.confidence, max_gap_seconds=self.max_gap,
                min_valid_fraction=window.required_valid_samples / len(samples), window_samples=len(samples),
            )
        except InvalidPoseWindow:
            return box_only

        mask = feature_validity(normalized)
        valid = mask[:, 52] & mask[:, 53]
        ratio = normalized[:, 53]
        angle = normalized[:, 52] * 90
        low = valid & (angle > self.angle) & (ratio > self.ratio)
        upright = valid & (angle < self.angle / 2) & (ratio < min(1.0, self.ratio))
        descent = box_drop = False
        if valid[-1] and ratio[-1] > self.ratio:
            invalid = np.flatnonzero(~valid)
            segment_start = invalid[-1] + 1 if invalid.size else 0
            current = samples[-1].bbox_xyxy
            height = current[3] - current[1]
            hip_velocity = None
            for start in np.flatnonzero(upright[:-1]):
                elapsed = samples[-1].timestamp - samples[start].timestamp
                if start < segment_start or elapsed >= self.onset_seconds:
                    continue
                previous = samples[start].bbox_xyxy
                standing_height = previous[3] - previous[1]
                hip_drop = (normalized[-1, 51] - normalized[start, 51]) * samples[-1].frame_height
                if hip_drop < self.min_hip_drop * standing_height:
                    continue
                # Shortening alone also occurs when bending or squatting.
                top_drop = (current[1] - previous[1]) / standing_height
                box_drop = (height <= self.max_box_height * standing_height
                            and top_drop >= self.min_box_top_drop
                            and top_drop / elapsed >= self.box_top_velocity)
                if not low[-1]:
                    if box_drop:
                        break
                    continue
                if hip_velocity is None:
                    hip_velocity = extract_kinematics(
                        samples, reference_height_px=None,
                        confidence_threshold=self.confidence, max_gap_seconds=self.max_gap,
                    ).hip_velocity_px_s
                descent = bool(np.any(hip_velocity[start + 1:] > self.velocity * standing_height))
                if descent or box_drop:
                    break
        reasons = tuple(name for present, name in (
            (bool(valid[-1] and angle[-1] > self.angle), "torso_horizontal"),
            (bool(valid[-1] and ratio[-1] > self.ratio), "wide_box"),
            (descent, "rapid_hip_descent"),
        ) if present)
        if box_drop:
            reasons += ("body_height_drop", "box_top_descent")
        return FallCandidate(window.track_id, min(len(reasons), 3) / 3, "rule_score",
                             bool(valid[-1]), (descent or box_drop) and len(reasons) >= self.minimum,
                             bool(low[-1] or box_drop), reasons, upright=bool(upright[-1]),
                             box_vertical_span=span)

    def reset(self) -> None:
        """The scorer derives evidence from the supplied window."""

    def close(self) -> None:
        """The scorer owns no external resources."""


class PretrainedDetector:
    """Own one estimator and one history for the current camera session."""

    def __init__(self, estimator, settings: Mapping, model_id: str):
        self.estimator = estimator
        self.scorer = RuleScorer(settings)
        self.buffer = PoseBuffer(**{key: settings[key] for key in BUFFER_KEYS if key in settings})
        self.model_id = model_id
        self._closed = False
        self._session = None
        self._latest = None
        self._last_sample_time = None
        self.last_poses = ()

    def process(self, packet: FramePacket) -> DetectionUpdate:
        if self._closed:
            raise RuntimeError("PretrainedDetector is closed")
        started = perf_counter()
        session = (packet.camera_id, packet.stream_session_id)
        if self._session != session:
            self.reset()
            self._session = session
        if self._latest is not None:
            if packet.frame_id == self._latest.frame_id:
                return self._latest
            if packet.frame_id < self._latest.frame_id:
                raise ValueError("frame IDs must increase within a session")

        self.last_poses = tuple(self.estimator.estimate(packet.image_bgr))
        sampled = self.buffer.add(packet, self.last_poses)
        candidates = ()
        warmup = self._latest.warmup_remaining_samples if self._latest else self.buffer.window_samples
        state: AIState = self._latest.ai_state if self._latest else "WARMUP"
        if sampled:
            now = packet.captured_mono
            gap = (self._last_sample_time is not None
                   and now - self._last_sample_time > self.buffer.max_pose_gap_seconds + 1e-9)
            self._last_sample_time = now
            windows = [self.buffer.window(track) for track in self.buffer.track_ids]
            candidates = tuple(
                candidate for window in windows
                if window is not None and (candidate := self.scorer.score(window)) is not None
            )
            warmup = min(
                (window.warmup_remaining for window in windows if window is not None),
                default=self.buffer.window_samples,
            )
            if not gap and any(candidate.valid_pose for candidate in candidates):
                state = "READY"
                warmup = 0
            else:
                state = "DEGRADED" if gap or state in ("READY", "DEGRADED") or not warmup else "WARMUP"
        self._latest = DetectionUpdate(
            *session, packet.frame_id, candidates, (perf_counter() - started) * 1000, self.model_id,
            sampled=sampled, warmup_remaining_samples=warmup, ai_state=state,
        )
        return self._latest

    def reset(self) -> None:
        self.estimator.reset()
        self.buffer.reset()
        self._session = self._latest = None
        self._last_sample_time = None
        self.last_poses = ()

    def close(self) -> None:
        if not self._closed:
            self.estimator.close()
            self._closed = True
