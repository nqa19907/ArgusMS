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
        self.confidence = settings.get("keypoint_confidence", 0.5)
        self.max_gap = settings.get("max_pose_gap_seconds", 0.3)
        if (not np.isfinite([self.angle, self.ratio, self.velocity, self.onset_seconds,
                             self.min_history_seconds]).all()
                or not 0 < self.angle < 90 or min(self.ratio, self.velocity, self.onset_seconds) <= 0
                or self.min_history_seconds <= 0
                or self.minimum not in (1, 2, 3)):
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
            window = replace(window, samples=window.samples[-count:], expected_samples=count)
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
        onset = descent = False
        if low[-1] and not low[-2]:
            invalid = np.flatnonzero(~valid)
            segment_start = invalid[-1] + 1 if invalid.size else 0
            # A person can drop rapidly while their torso still looks upright.
            # Include that part of the same continuous transition in the test.
            start = next((
                i for i in np.flatnonzero(upright[:-1])
                if i >= segment_start and samples[-1].timestamp - samples[i].timestamp < self.onset_seconds
            ), None)
            if start is not None:
                box = samples[start].bbox_xyxy
                motion = extract_kinematics(
                    samples[start:], reference_height_px=float(box[3] - box[1]),
                    confidence_threshold=self.confidence, max_gap_seconds=self.max_gap,
                )
                descent = bool(np.any(motion.hip_velocity_norm_s > self.velocity))
                onset = descent
        reasons = tuple(name for present, name in (
            (bool(valid[-1] and angle[-1] > self.angle), "torso_horizontal"),
            (bool(valid[-1] and ratio[-1] > self.ratio), "wide_box"),
            (descent, "rapid_hip_descent"),
        ) if present)
        # A fall toward the camera can shorten the visible body before the
        # torso looks horizontal. Compare boxes on this continuous track.
        box_drop = False
        if valid[-1] and ratio[-1] > self.ratio:
            current = samples[-1].bbox_xyxy
            height = current[3] - current[1]
            for i in range(len(samples) - 2, -1, -1):
                if not valid[i] or samples[-1].timestamp - samples[i].timestamp >= self.onset_seconds:
                    break
                if ratio[i] >= min(1.0, self.ratio):
                    continue
                previous = samples[i].bbox_xyxy
                standing_height = previous[3] - previous[1]
                if (height <= 0.80 * standing_height
                        and current[1] - previous[1] >= 0.25 * standing_height):
                    box_drop = True
                    break
        if box_drop:
            reasons += ("body_height_drop", "box_top_descent")
        return FallCandidate(window.track_id, min(len(reasons), 3) / 3, "rule_score",
                             bool(valid[-1]), (onset or box_drop) and len(reasons) >= self.minimum,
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
            windows = [self.buffer.window(track) for track in self.buffer.track_ids]
            candidates = tuple(
                candidate for window in windows
                if window is not None and (candidate := self.scorer.score(window)) is not None
            )
            warmup = min(
                (window.warmup_remaining for window in windows if window is not None),
                default=self.buffer.window_samples,
            )
            if any(candidate.valid_pose for candidate in candidates):
                state = "READY"
                warmup = 0
            else:
                state = "WARMUP" if warmup else "DEGRADED"
        self._latest = DetectionUpdate(
            *session, packet.frame_id, candidates, (perf_counter() - started) * 1000, self.model_id,
            sampled=sampled, warmup_remaining_samples=warmup, ai_state=state,
        )
        return self._latest

    def reset(self) -> None:
        self.estimator.reset()
        self.buffer.reset()
        self._session = self._latest = None
        self.last_poses = ()

    def close(self) -> None:
        if not self._closed:
            self.estimator.close()
            self._closed = True
