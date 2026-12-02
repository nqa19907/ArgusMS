import inspect
from pathlib import Path
from typing import Any
from backend.ai.mock import MockDetector
from backend.config import AISettings
from backend.contracts import DetectionUpdate, FallDetector, FramePacket


class ErrorDetector:
    """Safe fallback detector when pretrained weights or adapter cannot be loaded."""

    def __init__(self, reason: str) -> None:
        self.model_id = "error-unavailable"
        self.reason = reason

    def process(self, packet: FramePacket) -> DetectionUpdate:
        return DetectionUpdate(
            camera_id=packet.camera_id,
            stream_session_id=packet.stream_session_id,
            frame_id=packet.frame_id,
            candidates=(),
            inference_ms=0.0,
            model_id=self.model_id,
            warmup_remaining_samples=0,
            ai_state="ERROR",
        )

    def reset(self, stream_session_id: str) -> None:
        pass

    def close(self) -> None:
        pass


def _build_by_signature(cls: Any, available_kwargs: dict[str, Any]) -> Any:
    sig = inspect.signature(cls.__init__)
    kwargs: dict[str, Any] = {}
    for name, param in sig.parameters.items():
        if name == "self":
            continue
        if name in available_kwargs:
            kwargs[name] = available_kwargs[name]
        elif param.default is inspect.Parameter.empty and param.kind not in (
            inspect.Parameter.VAR_POSITIONAL,
            inspect.Parameter.VAR_KEYWORD,
        ):
            raise TypeError(f"{cls.__name__}.__init__ requires unhandled argument '{name}'")
    return cls(**kwargs)


def create_detector(ai_settings: AISettings) -> FallDetector:
    if ai_settings.mode == "mock":
        return MockDetector(trigger_fall=False)

    weights_path = Path(ai_settings.pose_weights)
    if not weights_path.exists():
        return ErrorDetector(reason=f"Missing pose weights at {weights_path}")

    try:
        from backend.ai.pose import PoseEstimator
        from backend.ai.pretrained import PretrainedDetector

        estimator = _build_by_signature(
            PoseEstimator,
            {
                "weights_path": str(weights_path),
                "pose_weights": str(weights_path),
                "weights": str(weights_path),
                "model_path": str(weights_path),
                "image_size": ai_settings.image_size,
                "imgsz": ai_settings.image_size,
                "settings": ai_settings,
                "ai_settings": ai_settings,
            },
        )
        return _build_by_signature(
            PretrainedDetector,
            {
                "estimator": estimator,
                "pose_estimator": estimator,
                "settings": ai_settings,
                "ai_settings": ai_settings,
                "model_id": ai_settings.model_id,
            },
        )
    except Exception as exc:
        return ErrorDetector(reason=f"Failed to load PretrainedDetector: {exc}")