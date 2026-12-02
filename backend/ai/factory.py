"""Construct detectors from the AI configuration."""

from __future__ import annotations

from collections.abc import Mapping
import hashlib
import json
from pathlib import Path
from typing import Any

import yaml

from backend.ai.interface import FallDetector
from backend.ai.mock import MockDetector
from backend.ai.pose import PROJECT_ROOT, PoseEstimator, artifact_hash
from backend.ai.pretrained import PretrainedDetector
from backend.ai.features import FEATURE_VERSION, WINDOW_SAMPLES
from backend.config import AISettings


def config_fingerprint(settings: Mapping[str, Any]) -> str:
    """Identify the same configuration whether read from YAML or from the backend."""
    normalized = AISettings.model_validate(settings).model_dump()
    return hashlib.sha256(json.dumps(normalized, sort_keys=True).encode()).hexdigest()


def load_settings(path: str | Path = "configs/ai.yaml") -> dict[str, Any]:
    path = Path(path)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    with path.open(encoding="utf-8") as stream:
        settings = yaml.safe_load(stream)
    if not isinstance(settings, dict):
        raise ValueError("AI configuration must be a YAML mapping")
    if settings.get("pose_schema", "COCO17") != "COCO17":
        raise ValueError("Only pose_schema=COCO17 is supported")
    return settings


def create_pose_estimator(settings: Mapping[str, Any]) -> PoseEstimator:
    return PoseEstimator(**{key: settings[key] for key in (
        "pose_weights", "device", "image_size", "tracker", "keypoint_confidence"
    ) if key in settings})


class ModelUnavailable(RuntimeError):
    """The configured pose model could not be opened or verified."""


def create_detector(settings: Mapping[str, Any]) -> FallDetector:
    """Create once per inference worker."""
    mode = settings.get("mode", "pretrained")
    if mode == "mock":
        return MockDetector()
    if mode != "pretrained":
        raise ValueError(f"Unsupported detector mode: {mode!r}; expected mock or pretrained")
    if settings.get("window_samples", WINDOW_SAMPLES) != WINDOW_SAMPLES:
        raise ValueError(f"{FEATURE_VERSION} requires {WINDOW_SAMPLES} samples")
    config_hash = config_fingerprint({**settings, "mode": mode})
    weights = PROJECT_ROOT / Path(settings.get("pose_weights", "models/yolo11n-pose.pt"))
    try:
        digest = artifact_hash(weights)
        expected = settings.get("pose_weights_sha256")
        if expected and digest != expected:
            raise ValueError(f"SHA-256 mismatch for {weights}")
        estimator = create_pose_estimator(settings)
    except Exception as exc:
        raise ModelUnavailable(f"MODEL_UNAVAILABLE: {weights}: {exc}") from exc
    try:
        model_id = f"{weights.stem}:{digest}:{FEATURE_VERSION}:rules-v2:{config_hash[:12]}"
        return PretrainedDetector(estimator, settings, model_id)
    except Exception:
        estimator.close()
        raise
