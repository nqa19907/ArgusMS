from collections import deque
import logging
import threading
import time
from typing import Callable
import cv2
from backend.ai.factory import ModelUnavailable, create_detector
from backend.ai.state_machine import FallStateMachine
from backend.alerts.events import EventService
from backend.camera.latest import LatestValue
from backend.camera.reader import CameraReader
from backend.config import AISettings, AppSettings
from backend.contracts import SCHEMA_VERSION, DetectionUpdate, FramePacket, StateTransition


logger = logging.getLogger(__name__)


class Pipeline:
    def __init__(
        self,
        app_settings: AppSettings,
        ai_settings: AISettings,
        reader: CameraReader,
        event_service: EventService,
        on_status_broadcast: Callable[[dict], None] | None = None,
    ) -> None:
        self.app_settings = app_settings
        self.ai_settings = ai_settings
        self.reader = reader
        self.event_service = event_service
        self._on_status_broadcast = on_status_broadcast

        self.latest_jpeg = LatestValue[bytes]()
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        settings = ai_settings.model_dump()
        try:
            self._detector = create_detector(settings)
        except ModelUnavailable as exc:
            logger.error("%s", exc)
            self._detector = None
        self._state_machine = FallStateMachine(settings)
        self.reader._on_session_reset = self.reset_session
        self._source_session: str | None = None
        self._source_generation = 0
        self._processed_generation = 0

        self._ai_state = self._initial_ai_state()
        self._model_id = (getattr(self._detector, "model_id", f"{ai_settings.mode}-v1")
                          if self._detector else "error-unavailable")
        self._last_inference_ms = 0.0
        self._warmup_remaining = ai_settings.window_samples if self._ai_state == "WARMUP" else 0
        self._fps_timestamps: deque[float] = deque(maxlen=30)
        self._last_jpeg_mono: float = 0.0

    def _initial_ai_state(self) -> str:
        if self._detector is None:
            return "ERROR"
        return "WARMUP" if self.ai_settings.mode == "pretrained" else "READY"

    def start(self, initial_source: str = "") -> None:
        self._stop_event.clear()
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._infer_loop, name="InferenceThread", daemon=True)
            self._thread.start()
        source = initial_source or self.app_settings.rtsp_url
        if source:
            self.reader.start(source)

    def stop(self) -> None:
        self._stop_event.set()
        self.reader.stop()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        if self._thread is None and self._detector is not None:
            self._detector.close()
        self._thread = None
        self.latest_jpeg.clear()

    def switch_camera(self, new_url: str, camera_label: str = "") -> None:
        self.reset_session()
        self.reader.start(new_url)

    def stop_camera(self) -> None:
        self.reader.stop()
        self.reset_session()
        self.latest_jpeg.clear()

    def reset_session(self, stream_session_id: str = "") -> None:
        with self._lock:
            self._source_session = stream_session_id
            self._source_generation += 1
            self._fps_timestamps.clear()
            self._ai_state = self._initial_ai_state()
            self._last_inference_ms = 0.0
            self._warmup_remaining = self.ai_settings.window_samples if self._ai_state == "WARMUP" else 0
            self._last_jpeg_mono = 0.0
            self.latest_jpeg.clear()

    def get_ai_status(self) -> dict:
        with self._lock:
            now = time.monotonic()
            while self._fps_timestamps and (now - self._fps_timestamps[0]) > 5.0:
                self._fps_timestamps.popleft()
            if len(self._fps_timestamps) >= 2:
                span = max(now - self._fps_timestamps[0], 1e-3)
                fps = round(len(self._fps_timestamps) / span, 1)
            else:
                fps = 0.0

            return {
                "state": self._ai_state,
                "mode": self.ai_settings.mode,
                "model_id": self._model_id,
                "processed_fps": fps,
                "last_inference_ms": round(self._last_inference_ms, 1),
                "warmup_remaining_samples": self._warmup_remaining,
            }

    def _process_packet(self, packet: FramePacket) -> None:
        with self._lock:
            if self._source_session is not None and self._source_session != packet.stream_session_id:
                return
            generation = self._source_generation

        now_mono = time.monotonic()
        if now_mono - self._last_jpeg_mono >= 1.0 / max(self.app_settings.preview_fps, 0.5):
            ok, buf = cv2.imencode(".jpg", packet.image_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
            with self._lock:
                if ok and generation == self._source_generation:
                    self.latest_jpeg.replace(buf.tobytes())
                    self._last_jpeg_mono = now_mono
        if self._detector is None:
            return

        try:
            if self._processed_generation != generation:
                self._detector.reset()
                self._state_machine.reset()
                self._processed_generation = generation
            update = self._detector.process(packet)
        except Exception:
            logger.exception("AI inference failed")
            update = DetectionUpdate(
                packet.camera_id, packet.stream_session_id, packet.frame_id,
                (), 0.0, self._model_id, ai_state="ERROR",
            )

        with self._lock:
            if generation != self._source_generation or self._stop_event.is_set():
                return
            state_changed = self._ai_state != update.ai_state
            if update.ai_state != "ERROR":
                self._fps_timestamps.append(time.monotonic())
            self._last_inference_ms = update.inference_ms
            self._model_id = update.model_id
            self._warmup_remaining = update.warmup_remaining_samples
            self._ai_state = update.ai_state
            transitions = () if update.is_test else self._state_machine.update(
                update, packet.captured_mono, captured_at_utc=packet.captured_at_utc,
            )

        if state_changed and self._on_status_broadcast is not None:
            self._on_status_broadcast(
                {"schema_version": SCHEMA_VERSION, "type": "ai.status", "ai": self.get_ai_status()}
            )
        for transition in transitions:
            candidate = transition.candidate
            if transition.just_confirmed and candidate is not None and transition.episode_id is not None:
                self.event_service.create_once(StateTransition(
                    state=transition.state,
                    just_confirmed=True,
                    episode_id=transition.episode_id,
                    camera_id=packet.camera_id,
                    stream_session_id=packet.stream_session_id,
                    track_id=candidate.track_id,
                    occurred_at_utc=transition.onset_at_utc or packet.captured_at_utc,
                    confirmed_at_utc=packet.captured_at_utc,
                    score=candidate.score,
                    score_kind=candidate.score_kind,
                    model_id=update.model_id,
                    reasons=candidate.reasons,
                ))

    def _infer_loop(self) -> None:
        last_seq = 0
        try:
            while not self._stop_event.is_set():
                packet, seq = self.reader.latest_frame.wait_newer(last_seq, timeout=0.3)
                last_seq = seq
                if packet is not None:
                    try:
                        self._process_packet(packet)
                    except Exception:
                        logger.exception("Could not process camera frame")
                        with self._lock:
                            self._ai_state = "ERROR"
        finally:
            if self._detector is not None:
                self._detector.close()
