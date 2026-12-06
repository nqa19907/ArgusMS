import os
from pathlib import Path
from typing import Literal
import yaml
from pydantic import BaseModel, Field


def _load_dotenv_if_present(env_path: str | Path = ".env") -> None:
    path = Path(env_path)
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


class AppSettings(BaseModel):
    camera_id: str = "living_room"
    camera_source: Literal["rtsp", "video", "webcam"] = "rtsp"
    rtsp_url: str = ""
    rtsp_transport: Literal["tcp", "udp"] = "tcp"
    open_timeout_ms: int = Field(default=5000, ge=500, le=30000)
    read_timeout_ms: int = Field(default=3000, ge=500, le=30000)
    reconnect_seconds: list[float] = Field(default_factory=lambda: [1.0, 2.0, 4.0, 8.0, 15.0])
    stale_frame_seconds: float = Field(default=3.0, gt=0.5)
    capture_queue_size: int = Field(default=1, ge=1, le=2)
    preview_fps: float = Field(default=24.0, ge=0.5, le=30.0)
    sqlite_path: str = "runtime/fallguard.db"
    app_env: Literal["development", "demo", "production", "test"] = "development"
    google_application_credentials: str = ""
    event_ttl_seconds: int = Field(default=60, ge=10, le=600)
    max_events_retained: int = Field(default=100, ge=10, le=1000)
    event_retention_days: int = Field(default=7, ge=1, le=90)


class AISettings(BaseModel):
    mode: Literal["mock", "pretrained"] = "mock"
    pose_weights: str = "models/yolo11n-pose.pt"
    pose_weights_sha256: str | None = None
    pose_schema: Literal["COCO17"] = "COCO17"
    device: str = "cpu"
    tracker: str = "bytetrack.yaml"
    keypoint_confidence: float = Field(default=0.5, ge=0, le=1)
    thresholds: dict[str, float] = Field(default_factory=dict)
    state_machine: dict[str, bool] = Field(default_factory=dict)
    image_size: int = 480
    sample_hz: float = 10
    window_samples: int = 30
    max_pose_gap_seconds: float = 0.3
    min_valid_window_fraction: float = 0.8
    confirmation_seconds: float = 2.0
    recovery_seconds: float = 3.0
    cooldown_seconds: float = 60.0


def load_settings(
    app_yaml_path: str | None = None,
    ai_yaml_path: str | None = None,
) -> tuple[AppSettings, AISettings]:
    _load_dotenv_if_present()
    app_path = Path(app_yaml_path or os.getenv("APP_CONFIG_PATH", "configs/app.yaml"))
    ai_path = Path(ai_yaml_path or os.getenv("AI_CONFIG_PATH", "configs/ai.yaml"))

    app_data = yaml.safe_load(app_path.read_text(encoding="utf-8")) if app_path.exists() else {}
    ai_data = yaml.safe_load(ai_path.read_text(encoding="utf-8")) if ai_path.exists() else {}

    if sqlite_path := os.getenv("FALLGUARD_SQLITE_PATH"):
        app_data["sqlite_path"] = sqlite_path
    if not (ai_yaml_path or os.getenv("AI_CONFIG_PATH")) and (mode := os.getenv("FALLGUARD_AI_MODE")):
        ai_data["mode"] = mode
    if os.getenv("APP_ENV"):
        app_data["app_env"] = os.getenv("APP_ENV")
    app_data["google_application_credentials"] = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "")

    return AppSettings(**(app_data or {})), AISettings(**(ai_data or {}))
