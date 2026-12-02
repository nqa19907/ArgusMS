from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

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


def _read_yaml_file(path: str | Path) -> dict:
    p = Path(path)
    if not p.is_file():
        return {}
    import yaml
    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


class AppSettings(BaseModel):
    camera_id: str = "living_room"
    camera_source: Literal["rtsp", "video", "webcam"] = "rtsp"
    rtsp_url: str = ""
    rtsp_transport: Literal["tcp", "udp"] = "tcp"
    open_timeout_ms: int = Field(default=5000, ge=500, le=60000)
    read_timeout_ms: int = Field(default=3000, ge=500, le=60000)
    reconnect_seconds: list[float] = Field(default_factory=lambda: [1.0, 2.0, 4.0, 8.0, 15.0])
    stale_frame_seconds: float = Field(default=3.0, gt=0.0)
    capture_queue_size: int = Field(default=1, ge=1, le=5)
    preview_fps: float = Field(default=3.0, gt=0.0, le=30.0)
    sqlite_path: str = "runtime/fallguard.db"
    app_env: Literal["development", "demo", "production"] = "development"
    event_ttl_seconds: int = Field(default=60, ge=10, le=600)
    max_events_retained: int = Field(default=100, ge=10, le=1000)
    event_retention_days: int = Field(default=7, ge=1, le=90)

    @field_validator("reconnect_seconds")
    @classmethod
    def _validate_reconnect(cls, v: list[float]) -> list[float]:
        if not v or any(x <= 0 for x in v):
            raise ValueError("reconnect_seconds must be a non-empty list of positive numbers")
        return v


class AISettings(BaseModel):
    model_config = ConfigDict(extra="allow")

    mode: Literal["mock", "pretrained"] = "pretrained"
    model_id: str = "pose-rules-v1"
    pose_weights: str = "models/yolo11n-pose.pt"
    image_size: int = Field(default=480, ge=160, le=1280)
    sample_hz: int = Field(default=10, ge=1, le=60)
    window_samples: int = Field(default=30, ge=5, le=300)
    max_pose_gap_seconds: float = Field(default=0.3, gt=0.0)
    min_valid_window_fraction: float = Field(default=0.8, gt=0.0, le=1.0)
    confirmation_seconds: float = Field(default=2.0, gt=0.0)
    recovery_seconds: float = Field(default=3.0, gt=0.0)
    cooldown_seconds: float = Field(default=60.0, ge=0.0)

    def get(self, key: str, default: Any = None) -> Any:
        return self.model_dump().get(key, default)

    def __getitem__(self, key: str) -> Any:
        return self.model_dump()[key]

    def __contains__(self, key: object) -> bool:
        return isinstance(key, str) and key in self.model_dump()

    def items(self):
        return self.model_dump().items()

    def keys(self):
        return self.model_dump().keys()

    def values(self):
        return self.model_dump().values()

def load_settings(
    app_yaml: str | Path = "configs/app.yaml",
    ai_yaml: str | Path = "configs/ai.yaml",
) -> tuple[AppSettings, AISettings]:
    _load_dotenv_if_present()
    app_data = _read_yaml_file(app_yaml)
    ai_data = _read_yaml_file(ai_yaml)

    env_app_env = os.getenv("APP_ENV")
    if env_app_env:
        app_data["app_env"] = env_app_env
    env_sqlite = os.getenv("FALLGUARD_SQLITE_PATH")
    if env_sqlite:
        app_data["sqlite_path"] = env_sqlite
    env_ai_mode = os.getenv("FALLGUARD_AI_MODE")
    if env_ai_mode:
        ai_data["mode"] = env_ai_mode

    return AppSettings(**app_data), AISettings(**ai_data)
