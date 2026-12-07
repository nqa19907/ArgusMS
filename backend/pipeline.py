from collections import deque
import logging
import threading
import time
from typing import Callable
import cv2
from backend.ai.factory import ModelUnavailable, create_detector
from backend.ai.interface import FallDetector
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
        detector: FallDetector | None = None,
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
        self._preview_thread: threading.Thread | None = None

        settings = ai_settings.model_dump()
        try:
            self._detector = detector if detector is not None else create_detector(settings)
        except ModelUnavailable as exc:
            logger.error("%s", exc)
            self._detector = None
        self._state_machine = FallStateMachine(settings)
        self.reader._on_session_reset = self.reset_session
        self._source_session: str | None = None
        self._source_generation = 0
        self._camera_command: str | None = None
        self._camera_in_progress: str | None = None
        self._fall_state = "WARMUP"
        self._processed_generation = 0

        self._ai_state = self._initial_ai_state()
        self._model_id = (getattr(self._detector, "model_id", f"{ai_settings.mode}-v1")
                          if self._detector else "error-unavailable")
        self._last_inference_ms = 0.0
        self._warmup_remaining = ai_settings.window_samples if self._ai_state == "WARMUP" else 0
        self._fps_timestamps: deque[float] = deque(maxlen=30)

    def _initial_ai_state(self) -> str:
        if self._detector is None:
            return "ERROR"
        return "WARMUP" if self.ai_settings.mode == "pretrained" else "READY"

    def start(self, initial_source: str = "") -> None:
        self._stop_event.clear()
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._infer_loop, name="InferenceThread", daemon=True)
            self._thread.start()
        if self._preview_thread is None or not self._preview_thread.is_alive():
            self._preview_thread = threading.Thread(target=self._preview_loop, name="PreviewThread", daemon=True)
            self._preview_thread.start()
        source = initial_source or self.app_settings.rtsp_url
        if source:
            self.switch_camera(source)

    def stop(self) -> None:
        self._stop_event.set()
        self.reader.latest_frame.clear()
        if self._preview_thread is not None:
            self._preview_thread.join()
            self._preview_thread = None
        if self._thread is not None:
            timeout = max(self.reader.open_timeout_ms, self.reader.read_timeout_ms) / 1000 + 3
            self._thread.join(timeout=timeout)
            if not self._thread.is_alive():
                self._thread = None
        else:
            self.reader.stop()
            if self._detector is not None:
                self._detector.close()
        self.latest_jpeg.clear()

    def switch_camera(self, new_url: str, camera_label: str = "") -> None:
        self._queue_camera(new_url)

    def stop_camera(self) -> None:
        self._queue_camera("")

    def _queue_camera(self, source: str) -> None:
        with self._lock:
            self._camera_command = source
            self._reset_session_locked("")
        self.reader.latest_frame.clear()
        self._broadcast_ai_status()

    def reset_session(self, stream_session_id: str = "") -> None:
        with self._lock:
            self._reset_session_locked(stream_session_id)
        self._broadcast_ai_status()

    def _reset_session_locked(self, stream_session_id: str) -> None:
        self._source_session = stream_session_id
        self._source_generation += 1
        self._fps_timestamps.clear()
        self._ai_state = self._initial_ai_state()
        self._fall_state = "WARMUP" if self._ai_state == "WARMUP" else "UNKNOWN"
        self._last_inference_ms = 0.0
        self._warmup_remaining = self.ai_settings.window_samples if self._ai_state == "WARMUP" else 0
        self.latest_jpeg.clear()

    def get_camera_status(self) -> dict:
        with self._lock:
            pending = self._camera_command if self._camera_command is not None else self._camera_in_progress
            if pending is not None:
                return {"id": self.reader.camera_id, "state": "CONNECTING" if pending else "STOPPED",
                        "last_frame_age_ms": None, "reconnect_attempts": 0}
        return self.reader.get_status()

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
                "fall_state": self._fall_state,
                "mode": self.ai_settings.mode,
                "model_id": self._model_id,
                "processed_fps": fps,
                "last_inference_ms": round(self._last_inference_ms, 1),
                "warmup_remaining_samples": self._warmup_remaining,
            }

    def _process_packet(self, packet: FramePacket) -> None:
        with self._lock:
            if self._camera_command is not None or (
                self._source_session is not None and self._source_session != packet.stream_session_id
            ):
                return
            generation = self._source_generation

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

            if update.sampled:
                states = {item.state for item in transitions}
                fallback = "WARMUP" if update.ai_state == "WARMUP" else "UNKNOWN"
                order = ("CONFIRMED", "SUSPECTED", "RECOVERY", "LATCHED", "NORMAL", "UNKNOWN")
                fall_state = next((state for state in order if state in states), fallback)
                state_changed |= self._fall_state != fall_state
                self._fall_state = fall_state

        if state_changed:
            self._broadcast_ai_status()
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

    def _broadcast_ai_status(self) -> None:
        if self._on_status_broadcast is not None:
            self._on_status_broadcast(
                {"schema_version": SCHEMA_VERSION, "type": "ai.status", "ai": self.get_ai_status()}
            )

    def _apply_camera_command(self) -> None:
        with self._lock:
            source = self._camera_command
            if source is None:
                return
            self._camera_command = None
            self._camera_in_progress = source
        try:
            if source:
                self.reader.start(source)
            else:
                self.reader.stop()
        finally:
            with self._lock:
                self._camera_in_progress = None

    def _preview_loop(self) -> None:
        interval = 1.0 / self.app_settings.preview_fps
        deadline = time.monotonic()
        last_seq = 0
        while not self._stop_event.is_set():
            with self._lock:
                generation = self._source_generation
                packet, seq = self.reader.latest_frame.get()
                if self._camera_command is not None or (
                    packet is not None and self._source_session is not None
                    and packet.stream_session_id != self._source_session
                ):
                    packet = None
            if packet is not None and seq != last_seq:
                last_seq = seq
                try:
                    ok, buf = cv2.imencode(".jpg", packet.image_bgr, [cv2.IMWRITE_JPEG_QUALITY, 75])
                    if ok:
                        jpeg = buf.tobytes()
                        with self._lock:
                            if generation == self._source_generation and not self._stop_event.is_set():
                                self.latest_jpeg.replace(jpeg)
                except cv2.error:
                    logger.exception("Could not encode camera preview")
            deadline += interval
            now = time.monotonic()
            if deadline <= now:
                deadline = now + interval
            self._stop_event.wait(deadline - now)

    def _infer_loop(self) -> None:
        last_seq = 0
        try:
            while not self._stop_event.is_set():
                self._apply_camera_command()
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
            self.reader.stop()
            if self._detector is not None:
                self._detector.close()
