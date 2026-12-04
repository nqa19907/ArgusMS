"""
Feature extraction for elderly fall detection.

This module provides:
1. extract_kinematics(): Calculate motion features from pose data.
2. normalize_window(): Normalize pose sequences into (30, 54) arrays.

Input:
    COCO-17 keypoints, bounding boxes, and timestamps.

Output:
    Motion features and normalized pose windows.

Note:
    This module does not run YOLO or classify falls.
"""


from __future__ import annotations
from dataclasses import dataclass
from typing import Sequence

from backend.ai.buffer import PoseWindow

import numpy as np

POSE_SCHEMA = "COCO17"
FEATURE_VERSION = "coco17_window54_v2"


SAMPLE_HZ = 10
WINDOW_SAMPLES = 30
INPUT_DIM = 54

MAX_POSE_GAP_SECONDS = 0.3
MIN_VALID_WINDOW_FRACTION = 0.8

LEFT_SHOULDER = 5
RIGHT_SHOULDER = 6
LEFT_HIP = 11
RIGHT_HIP = 12

_EPS = 1e-6
_TORSO_JOINTS = [LEFT_SHOULDER, RIGHT_SHOULDER, LEFT_HIP, RIGHT_HIP]

class InvalidPoseWindow(ValueError):
    """Raised when a pose window must not be used for inference."""

@dataclass(frozen=True)
class PoseSample:
    """One timestamped observation produced upstream by PoseBuffer.

    keypoints: (17, 3) array of (x_px, y_px, confidence), or None.
    bbox_xyxy: (x1, y1, x2, y2) in pixels, or None.
    timestamp: monotonic elapsed seconds (or verified video timeline seconds).
    frame_id: optional original frame identity; never count duplicates.
    """

    timestamp : float
    keypoints : np.ndarray | None
    bbox_xyxy : tuple[float, float, float, float] | None
    frame_width : int
    frame_height : int
    frame_id : int | None = None

@dataclass(frozen=True)
class Kinematics:
    """Per-sample signals; NaN means unavailable, not zero motion."""
    timestamps : np.ndarray
    torso_angle_deg : np.ndarray
    box_aspect_ratio : np.ndarray
    hip_y_px : np.ndarray
    hip_velocity_px_s : np.ndarray
    hip_velocity_norm_s : np.ndarray
    angular_velocity_deg_s : np.ndarray
    valid_pose : np.ndarray
    valid_fraction : float

    
def _check_sample(sample : PoseSample) -> None:
    if not np.isfinite(sample.timestamp):
        raise ValueError("timestamps must be finite")
    if sample.frame_width <=0 or sample.frame_height <= 0:
        raise ValueError("frame dimensions must be positive")
    if sample.keypoints is not None:
        points = np.asarray(sample.keypoints)
        if not points.shape == (17,3):
            raise ValueError(f"Expected COCO-17 shape (17, 3), got {points.shape}")

def _clean_keypoints(sample : PoseSample, confidence_threshold):
    """Return (17,3), with missing/low-quality joints set to (0,0,0)."""
    clean = np.zeros((17,3), dtype = np.float64)
    if sample.keypoints is None:
        return clean
    raw = np.asarray(sample.keypoints, dtype= np.float64)
    trust_worthy = (
        np.isfinite(raw).all(axis=1)
        & (raw[:,2] >= confidence_threshold)
        & (raw[:,2] <= 1.0)
    )
    clean[trust_worthy] = raw[trust_worthy]
    return clean

def _geometry(points : np.ndarray) -> tuple[float, float, float]:
    """Return (hip_y_px, torso_angle_deg, torso_length_px)."""
    shoulders_and_hips = (LEFT_SHOULDER, RIGHT_SHOULDER, LEFT_HIP, RIGHT_HIP)
    if not all(points[index,2] > 0 for index in shoulders_and_hips):
        return np.nan, np.nan, np.nan

    shoulder = (points[LEFT_SHOULDER,:2] + points[RIGHT_SHOULDER,:2])/2
    hip = (points[LEFT_HIP,:2] + points[RIGHT_HIP,:2])/2
    torso = shoulder - hip
    length = float(np.linalg.norm(torso))
    if length < _EPS:
        return np.nan, np.nan, np.nan
    # 0 degrees = vertical, 90 degrees = horizontal in the image.
    angle = float(np.degrees(np.arctan2(abs(torso[0]), abs(torso[1]))))
    return float(hip[1]), angle, length       

def _hip_y(points : np.ndarray) -> float:
    if points[LEFT_HIP,2] <=0 or points[RIGHT_HIP,2] <= 0:
        return np.nan
    return float((points[LEFT_HIP,1]+points[RIGHT_HIP,1])/2)

def _box_ratio(box : tuple[float, float, float, float] | None) -> float:
    if box is None:
        return np.nan
    values = np.asarray(box, dtype= np.float64)
    if values.shape != (4,) or not np.isfinite(values).all():
        return np.nan
    width = values[2] - values[0]
    length = values[3] - values[1]
    if width <=0 or length <=0 :
        return np.nan
    return float(width/length)


def extract_kinematics(
        window : Sequence[PoseSample],
        *,
        reference_height_px : float | None,
        confidence_threshold : float,
        max_gap_seconds : float
) -> Kinematics:
    """Calculate image-plane kinematics from a timestamped pose sequence.

    ``reference_height_px`` is a *previously observed standing-person height*.
    Without a reliable reference, normalized hip velocity stays NaN (unknown).
    Time differences <= 0 or > max_gap_seconds are not used for derivatives.
    """
    if reference_height_px is not None and (
        not np.isfinite(reference_height_px) or reference_height_px <= 0
    ):
        raise ValueError("reference_height_px must be positive and finite")
    if not 0 <= confidence_threshold <= 1:
        raise ValueError("confidencethreshold must be between 0 and 1")
    if(max_gap_seconds <=0 or not np.isfinite(max_gap_seconds)):
        raise ValueError("max gap seconds must be finite and bigger than 0")
    samples = list(window)
    if not samples:
        raise ValueError("window must not be empty")

    n = len(samples)
    times = np.zeros(n, dtype=np.float64)
    angles = np.full(n, np.nan, dtype=np.float64)
    ratios = np.full(n, np.nan, dtype=np.float64)
    hips = np.full(n, np.nan, dtype=np.float64)
    velocity_px = np.full(n, np.nan, dtype=np.float64)
    velocity_norm = np.full(n, np.nan, dtype=np.float64)
    angular_velocity = np.full(n, np.nan, dtype=np.float64)

    for i, sample in enumerate(samples):
        _check_sample(sample)
        times[i] = sample.timestamp
        points = _clean_keypoints(sample, confidence_threshold)
        hips[i] = _hip_y(points)
        _, angles[i], _ = _geometry(points)
        ratios[i] = _box_ratio(sample.bbox_xyxy)

    valid_pose = np.isfinite(angles)
    for i in range(1, n):
        dt = times[i] - times[i - 1]
        if not 0 < dt <= max_gap_seconds + 1e-9:
            continue
        if np.isfinite(hips[i]) and np.isfinite(hips[i - 1]):
            velocity_px[i] = (hips[i] - hips[i - 1]) / dt
            if reference_height_px is not None:
                velocity_norm[i] = velocity_px[i] / reference_height_px
        if valid_pose[i] and valid_pose[i - 1]:
            angular_velocity[i] = (angles[i] - angles[i - 1]) / dt

    return Kinematics(
        timestamps=times,
        torso_angle_deg=angles,
        box_aspect_ratio=ratios,
        hip_y_px=hips,
        hip_velocity_px_s=velocity_px,
        hip_velocity_norm_s=velocity_norm,
        angular_velocity_deg_s=angular_velocity,
        valid_pose=valid_pose,
        valid_fraction=float(np.mean(valid_pose)),
    )


def from_pose_window(window: PoseWindow) -> tuple[PoseSample, ...]:
    return tuple(
        PoseSample(
            timestamp=sample.timestamp,
            keypoints=sample.pose.keypoints if sample.pose is not None else None,
            bbox_xyxy=tuple(sample.pose.bbox_xyxy) if sample.pose is not None else None,
            frame_width=sample.image_width,
            frame_height=sample.image_height,
            frame_id=sample.frame_id,
        )
        for sample in window.samples
    )


def feature_validity(features: np.ndarray) -> np.ndarray:
    """Return a mask that distinguishes missing features from real zeros."""
    joints = features[:, :51].reshape(-1, 17, 3)
    trusted = joints[:, :, 2] > 0
    shoulder = joints[:, [LEFT_SHOULDER, RIGHT_SHOULDER], :2].mean(axis=1)
    hip = joints[:, [LEFT_HIP, RIGHT_HIP], :2].mean(axis=1)
    torso = trusted[:, _TORSO_JOINTS].all(axis=1) & (np.linalg.norm(shoulder - hip, axis=1) > 0)
    mask = np.empty(features.shape, dtype=bool)
    mask[:, :51] = np.repeat(trusted, 3, axis=1)
    mask[:, 51:53] = torso[:, None]
    mask[:, 53] = features[:, 53] > 0
    return mask


def normalize_window(
    window: Sequence[PoseSample],
    *,
    confidence_threshold: float = 0.5,
    max_gap_seconds: float = MAX_POSE_GAP_SECONDS,
    min_valid_fraction: float = MIN_VALID_WINDOW_FRACTION,
    max_box_ratio: float = 3.0,
    window_samples: int = WINDOW_SAMPLES,
) -> np.ndarray:
    """Convert 30 COCO-17 observations into a float32 matrix of shape (30,54).

    Columns 0:51: 17 * (x_relative, y_relative, confidence).
    Column 51: absolute hip y divided by frame height (0 when unavailable).
    Column 52: torso angle divided by 90 degrees (0 when unavailable).
    Column 53: box width/height clipped to [0, max_box_ratio].

    All joints use ONE common origin (first valid hip) and ONE common scale
    (median reliable torso length across the whole window). This preserves
    downward hip movement; origin is NOT reset for each frame.

    Invalid joints have coordinates and confidence set to zero. A window with
    too few valid poses, duplicate timestamps/IDs, or a long gap is rejected.
    """
    samples = list(window)
    if window_samples < 1 or len(samples) != window_samples:
        raise InvalidPoseWindow(
            f"Expected {window_samples} samples, received {len(samples)}"
        )
    if not 0 <= confidence_threshold <= 1:
        raise ValueError("confidence_threshold must be between 0 and 1")
    if not np.isfinite(max_gap_seconds) or max_gap_seconds <= 0:
        raise ValueError("max_gap_seconds must be positive and finite")
    if not 0 < min_valid_fraction <= 1:
        raise ValueError("min_valid_fraction must be in (0, 1]")
    if max_box_ratio <= 0 or not np.isfinite(max_box_ratio):
        raise ValueError("max_box_ratio must be finite and positive")

    for sample in samples:
        _check_sample(sample)
    timestamps = np.asarray([sample.timestamp for sample in samples])
    gaps = np.diff(timestamps)
    if np.any(gaps <= 0):
        raise InvalidPoseWindow("Duplicate or non-increasing timestamps")
    if np.any(gaps > max_gap_seconds + 1e-9):
        raise InvalidPoseWindow("Pose gap exceeds maximum; reset/warm up buffer")

    frame_ids = [sample.frame_id for sample in samples if sample.frame_id is not None]
    if len(frame_ids) != len(set(frame_ids)):
        raise InvalidPoseWindow("Repeated frame_id must not count as new sample")

    dimensions = {(sample.frame_width, sample.frame_height) for sample in samples}
    if len(dimensions) != 1:
        raise InvalidPoseWindow("Frame resolution changed within the window")

    clean = [_clean_keypoints(sample, confidence_threshold) for sample in samples]
    geometry = [_geometry(points) for points in clean]
    good_indices = [i for i, (_, angle, length) in enumerate(geometry)
                    if np.isfinite(angle) and np.isfinite(length)]
    if len(good_indices) / window_samples + 1e-9 < min_valid_fraction:
        raise InvalidPoseWindow("Not enough reliable shoulder/hip observations")

    first = good_indices[0]
    first_hip = (clean[first][LEFT_HIP, :2] + clean[first][RIGHT_HIP, :2]) / 2
    lengths = np.asarray([geometry[i][2] for i in good_indices])
    common_scale = float(np.median(lengths))
    if not np.isfinite(common_scale) or common_scale <= _EPS:
        raise InvalidPoseWindow("No usable common torso scale")

    height = samples[0].frame_height
    result = np.zeros((window_samples, INPUT_DIM), dtype=np.float32)
    for i, (sample, points) in enumerate(zip(samples, clean)):
        relative = np.zeros_like(points)
        valid_joints = points[:, 2] > 0
        relative[valid_joints, :2] = (
            points[valid_joints, :2] - first_hip
        ) / common_scale
        relative[valid_joints, 2] = points[valid_joints, 2]
        result[i, :51] = relative.reshape(-1)

        hip_y, angle, _ = geometry[i]
        if np.isfinite(hip_y):
            result[i, 51] = float(np.clip(hip_y / height, 0.0, 1.0))
        if np.isfinite(angle):
            result[i, 52] = float(angle / 90.0)
        ratio = _box_ratio(sample.bbox_xyxy)
        if np.isfinite(ratio):
            result[i, 53] = float(np.clip(ratio, 0.0, max_box_ratio))

    return result