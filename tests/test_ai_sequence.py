"""Temporal regression cases for pretrained fall scoring."""

from dataclasses import replace
import gc
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
import unittest
from unittest.mock import Mock, patch

import numpy as np

from backend.ai.factory import config_fingerprint, load_settings as load_ai_yaml
from backend.ai.features import InvalidPoseWindow, extract_kinematics, from_pose_window, normalize_window
from backend.ai.pose import TrackedPose
from backend.ai.pretrained import PretrainedDetector
from backend.ai.state_machine import FallStateMachine
from backend.alerts.events import EventService
from backend.camera.reader import CameraReader
from backend.config import AISettings, AppSettings, load_settings
from backend.contracts import FramePacket
from backend.pipeline import Pipeline
from backend.storage import Storage
from evaluation.evaluate import replay_cache, replay_events, summarize
from evaluation.extract import extract_clip, normalize_window as offline_features


def observation(kind):
    points = np.zeros((17, 3), dtype=np.float32)
    valid = np.zeros(17, dtype=bool)
    valid[[5, 6, 11, 12]] = True
    hip_x, hip_y = (50, 35) if kind == "standing" else (50, 65)
    shoulder_x, shoulder_y = (20, 65) if kind in ("lying", "bend") else (50, hip_y - 30)
    points[[5, 6]] = [[shoulder_x - 2, shoulder_y, 1], [shoulder_x + 2, shoulder_y, 1]]
    points[[11, 12]] = [[hip_x - 2, hip_y, 1], [hip_x + 2, hip_y, 1]]
    box = [10, 50, 85, 80] if kind == "lying" else [35, 5, 65, 85]
    if kind == "occluded":
        points[5] = 0
        valid[5] = False
    return TrackedPose(1, np.array(box), 1, points, valid)


class FakeEstimator:
    def estimate(self, image):
        return [self.pose] if self.pose is not None else []

    def reset(self):
        pass

    def close(self):
        pass


class SequenceTests(unittest.TestCase):
    def setUp(self):
        self.estimator = FakeEstimator()
        self.detector = PretrainedDetector(self.estimator, {}, "fixture")
        self.machine = FallStateMachine()
        self.clock = -0.1
        self.frame_id = 0
        self.image = np.zeros((100, 100, 3), np.uint8)
        self.transitions = []

    def feed(self, kind, count, gap=0.1, session="session"):
        self.estimator.pose = observation(kind) if isinstance(kind, str) else kind
        transitions = []
        for index in range(count):
            self.clock += gap if index == 0 else 0.1
            packet = FramePacket("camera", session, self.frame_id, self.clock, "", self.image)
            self.frame_id += 1
            self.update = self.detector.process(packet)
            transitions.extend(self.machine.update(self.update, self.clock))
        self.transitions.extend(transitions)
        return [transition.state for transition in transitions]

    def test_sit_vs_fall(self):
        for kind in ("sit", "bend"):
            self.feed("standing", 35)
            self.assertNotIn("SUSPECTED", self.feed(kind, 30))
        self.feed("standing", 35)
        self.assertIn("SUSPECTED", self.feed("lying", 1))
        self.assertIn("CONFIRMED", self.feed("lying", 20))

    def test_fall_during_full_window_warmup(self):
        self.feed("standing", 12)
        self.assertFalse(self.detector.buffer.window(1).ready)
        self.assertIn("SUSPECTED", self.feed("lying", 1))
        self.assertNotIn("CONFIRMED", self.feed("lying", 19))
        self.assertEqual(self.feed("lying", 2).count("CONFIRMED"), 1)

    def test_shortening_box_can_signal_fall_with_vertical_torso(self):
        self.feed("standing", 35)
        pose = replace(observation("sit"), bbox_xyxy=np.array([15, 45, 85, 85]))
        self.estimator.pose = pose
        self.clock += 0.1
        packet = FramePacket("camera", "session", self.frame_id, self.clock, "", self.image)
        update = self.detector.process(packet)
        self.assertIn("body_height_drop", update.candidates[0].reasons)
        self.assertEqual(self.machine.update(update, self.clock)[0].state, "SUSPECTED")

    def test_descent_can_precede_the_last_upright_sample(self):
        self.feed("standing", 35)
        self.assertNotIn("SUSPECTED", self.feed("sit", 2))
        self.assertIn("SUSPECTED", self.feed("lying", 1))
        self.assertEqual(self.feed("lying", 20).count("CONFIRMED"), 1)

    def test_no_repeat_and_recovery(self):
        self.assertNotIn("CONFIRMED", self.feed("lying", 50))
        self.feed("standing", 35)
        self.assertEqual(self.feed("lying", 1201).count("CONFIRMED"), 1)
        first = next(t for t in self.transitions if t.just_confirmed)
        self.assertEqual(self.machine.update(self.update, self.clock), ())
        self.assertNotIn("CONFIRMED", self.feed(None, 1))
        new_track = replace(observation("lying"), track_id=2)
        self.assertNotIn("CONFIRMED", self.feed(new_track, 12))
        self.assertNotIn("CONFIRMED", self.feed("lying", 12))
        self.assertIn("LATCHED", self.feed("lying", 1))
        self.assertIn("RECOVERY", self.feed("standing", 30))
        self.assertIn("LATCHED", self.feed("lying", 1))
        self.assertIn("RECOVERY", self.feed("standing", 31))
        self.assertEqual(self.feed("lying", 22).count("CONFIRMED"), 1)
        episodes = {t.episode_id for t in self.transitions if t.just_confirmed}
        self.assertEqual(len(episodes), 2)
        self.assertIn(first.episode_id, episodes)

    def test_recovery_must_also_wait_for_cooldown(self):
        self.machine = FallStateMachine({"confirmation_seconds": 0.1, "cooldown_seconds": 8.0})
        self.feed("standing", 35)
        self.assertIn("CONFIRMED", self.feed("lying", 2))
        self.assertNotIn("NORMAL", self.feed("standing", 31))
        self.assertNotIn("CONFIRMED", self.feed("lying", 5))
        self.assertIn("NORMAL", self.feed("standing", 51))
        self.assertIn("CONFIRMED", self.feed("lying", 2))

    def test_week_three_rules_filter_wide_bend_and_gradual_squat(self):
        settings = load_ai_yaml()
        self.detector = PretrainedDetector(self.estimator, settings, "fixture")
        self.machine = FallStateMachine(settings)
        standing = observation("standing")
        self.feed(standing, 20)
        bend = observation("bend")
        points = bend.keypoints.copy()
        points[[5, 6, 11, 12], 1] = 35
        wide_bend = replace(bend, keypoints=points, bbox_xyxy=np.array([18, 35, 76, 85]))
        self.assertNotIn("SUSPECTED", self.feed(wide_bend, 5))
        self.feed(standing, 20)
        for i in range(1, 12):
            box = np.array([35 - i, 5 + 3 * i, 65 + i, 85])
            points = standing.keypoints.copy()
            points[[5, 6, 11, 12], 1] += 2 * i
            squat = replace(standing, keypoints=points, bbox_xyxy=box)
            self.assertNotIn("SUSPECTED", self.feed(squat, 1))
        self.assertNotIn("SUSPECTED", self.feed(squat, 10))
        self.feed(standing, 20)
        self.assertIn("CONFIRMED", self.feed("lying", 4))

    def test_frame_translation_and_single_frame_pose_jump_do_not_confirm(self):
        self.feed("standing", 35)
        standing = observation("standing")
        shifted = standing.keypoints.copy()
        shifted[standing.valid_keypoints, 1] += 10
        shake = replace(standing, bbox_xyxy=standing.bbox_xyxy + [0, 10, 0, 10],
                        keypoints=shifted)
        self.assertNotIn("SUSPECTED", self.feed(shake, 1))
        self.feed("standing", 5)
        self.machine = FallStateMachine({"confirmation_seconds": 0.1})
        self.assertIn("SUSPECTED", self.feed("lying", 1))
        self.assertNotIn("CONFIRMED", self.feed("standing", 10))

    def test_pretrained_confirms_at_eight_and_nine_fps(self):
        for fps in (8, 9):
            with self.subTest(fps=fps):
                estimator = FakeEstimator()
                detector = PretrainedDetector(estimator, {}, "fixture")
                machine = FallStateMachine()
                confirmed = []
                for i in range(8 * fps):
                    timestamp = i / fps
                    estimator.pose = observation("standing" if timestamp < 4 else "lying")
                    update = detector.process(FramePacket(
                        "camera", "session", i, timestamp, "", self.image,
                    ))
                    confirmed.extend(t for t in machine.update(update, timestamp) if t.just_confirmed)
                self.assertEqual(update.ai_state, "READY")
                self.assertEqual(update.warmup_remaining_samples, 0)
                self.assertEqual(len(confirmed), 1)
                self.assertAlmostEqual(confirmed[0].timestamp, 6.0)

    def test_gap_resets(self):
        self.feed("standing", 35)
        self.assertIn("SUSPECTED", self.feed("lying", 15))
        states = self.feed("lying", 1, gap=0.5)
        self.assertEqual(self.update.ai_state, "DEGRADED")
        self.assertIn("UNKNOWN", states)
        self.assertNotIn("CONFIRMED", states + self.feed("lying", 50))
        self.assertEqual(self.update.ai_state, "READY")

    def test_same_low_box_cannot_confirm_after_torso_is_lost(self):
        self.machine = FallStateMachine({"confirmation_seconds": 0.1})
        self.feed("standing", 35)
        self.assertIn("SUSPECTED", self.feed("lying", 1))
        covered = replace(observation("occluded"), bbox_xyxy=observation("lying").bbox_xyxy)
        self.assertEqual(self.feed(covered, 1), ["UNKNOWN"])
        self.assertFalse(self.update.candidates[0].valid_pose)
        self.assertEqual(self.update.ai_state, "DEGRADED")
        self.assertNotIn("CONFIRMED", self.feed("lying", 50))

    def test_person_leaves_during_onset_and_reconnect_starts_without_old_history(self):
        self.feed("standing", 35)
        self.assertIn("SUSPECTED", self.feed("lying", 1))
        self.assertIn("UNKNOWN", self.feed(None, 1))
        self.assertEqual(self.update.ai_state, "DEGRADED")
        self.assertNotIn("CONFIRMED", self.feed("lying", 1, session="new-session"))
        self.assertEqual(self.update.ai_state, "WARMUP")
        self.assertNotIn("CONFIRMED", self.feed("lying", 35, session="new-session"))

    def test_missing_joints_cancel_confirmation(self):
        self.feed("standing", 35)
        self.assertIn("SUSPECTED", self.feed("lying", 15))
        self.assertIn("UNKNOWN", self.feed("occluded", 1))
        self.assertNotIn("CONFIRMED", self.feed("lying", 50))

    def test_shared_features_and_time_guards(self):
        self.feed("standing", 30)
        self.feed("lying", 1)
        window = self.detector.buffer.window(1)
        samples = from_pose_window(window)
        online = normalize_window(samples)
        offline, valid = offline_features(window)
        np.testing.assert_array_equal(online, offline)
        self.assertTrue(valid[-1, 52])
        self.assertEqual(float(online[0, 52]), 0)
        self.assertEqual(float(online[-1, 52]), 1)
        duplicate = (*samples[:-1], replace(samples[-1], timestamp=samples[-2].timestamp))
        with self.assertRaises(InvalidPoseWindow):
            normalize_window(duplicate)
        motion = extract_kinematics(duplicate, reference_height_px=80,
                                    confidence_threshold=0.5, max_gap_seconds=0.3)
        self.assertTrue(np.isnan(motion.hip_velocity_norm_s[-1]))

    def test_cache_replay_matches_runtime(self):
        frames = [(i, i / 8, np.full((100, 100, 3), i >= 11, np.uint8)) for i in range(65)]
        estimator = self.estimator
        estimator.estimate = lambda image: [observation("lying" if image[0, 0, 0] else "standing")]
        intervals = [{"clip_id": "fixture", "label": "fall", "onset_s": 1.25,
                      "impact_s": 1.375, "end_s": 7.0}]

        class Source:
            fps = 8

            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def __iter__(self):
                return iter(frames)

        class VariableDeliverySource(Source):
            def __iter__(self):
                for frame in super().__iter__():
                    if frame[0] % 2:
                        sleep(0.002)
                    yield frame

        with TemporaryDirectory() as folder:
            source = Path(folder) / "source"
            source.touch()
            output = Path(folder) / "fixture.npz"
            clip = {"clip_id": "fixture", "path": str(source), "camera_id": "cam", "fps": "8"}
            with patch("evaluation.extract.FrameSource", Source), patch("evaluation.evaluate.FrameSource", Source):
                extract_clip(clip, estimator, {}, output=output, model_hash="fixture", intervals=intervals)
                direct = replay_events(self.detector, clip, intervals, {})
            with patch("evaluation.evaluate.FrameSource", VariableDeliverySource):
                variable_delivery = replay_events(self.detector, clip, intervals, {})
            cached = replay_cache(self.detector, clip, intervals, {}, output)
        self.assertEqual(direct[0], [3.375])
        self.assertEqual(direct[:2], variable_delivery[:2])
        self.assertEqual(direct[:2], cached[:2])
        self.assertEqual(direct[3], cached[3])

    def test_event_matching_counts_duplicates_and_unmatched(self):
        falls = [{"label": "fall", "onset_s": 1, "impact_s": 2, "end_s": 6}]
        result = summarize([3, 4, 10], falls, 12)
        self.assertEqual((result["tp"], result["fp"], result["fn"], result["duplicates"]), (1, 1, 0, 1))


class BackendPipelineTests(unittest.TestCase):
    def test_pretrained_confirms_once_with_frame_timestamps(self):
        _, settings = load_settings()
        self.assertEqual(config_fingerprint(load_ai_yaml()), config_fingerprint(settings.model_dump()))
        settings.confirmation_seconds = 2.0
        self.assertTrue(settings.pose_weights_sha256)
        self.assertEqual(settings.thresholds["torso_angle_degrees"], 60)
        estimator = FakeEstimator()
        status = Mock()
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(gc.collect)
        storage = Storage(str(Path(folder.name) / "events.db"))
        events = Mock()
        real_service = EventService(storage, on_ws_event=events)
        service = Mock(wraps=real_service)
        with (
            patch("backend.ai.factory.artifact_hash", return_value=settings.pose_weights_sha256),
            patch("backend.ai.factory.create_pose_estimator", return_value=estimator),
        ):
            pipeline = Pipeline(AppSettings(), settings, CameraReader("cam"), service, status)
        pipeline.reset_session("fixture")
        try:
            image = np.zeros((100, 100, 3), np.uint8)
            for i in range(70):
                estimator.pose = observation("standing" if i < 35 else "lying")
                pipeline._process_packet(FramePacket(
                    "cam", "fixture", i, i / 10, f"2026-11-25T02:00:{i // 10:02}.{i % 10}Z", image,
                ))
            service.create_once.assert_called_once()
            event = service.create_once.call_args.args[0]
            self.assertEqual(event.occurred_at_utc, "2026-11-25T02:00:03.5Z")
            self.assertEqual(event.confirmed_at_utc, "2026-11-25T02:00:05.5Z")
            self.assertTrue(event.episode_id)
            self.assertTrue(event.model_id.endswith(config_fingerprint(settings.model_dump())[:12]))
            self.assertIn("low_posture_sustained", event.reasons)
            self.assertEqual(pipeline.get_ai_status()["state"], "READY")
            states = [call.args[0]["ai"]["fall_state"] for call in status.call_args_list
                      if call.args[0]["type"] == "ai.status"]
            self.assertIn("SUSPECTED", states)
            self.assertIn("CONFIRMED", states)
            self.assertLess(states.index("SUSPECTED"), states.index("CONFIRMED"))
            stored, _ = storage.list_events()
            self.assertEqual(len(stored), 1)
            replayed, created = real_service.create_once(event)
            self.assertFalse(created)
            self.assertEqual(replayed["event_id"], stored[0]["event_id"])
            real_service.acknowledge(replayed["event_id"])
            pipeline._process_packet(FramePacket("cam", "fixture", 70, 7.0, "", image))
            self.assertEqual(pipeline.get_ai_status()["fall_state"], "LATCHED")
            service.create_once.assert_called_once()
            events.assert_called_once()
        finally:
            pipeline.stop()

    def test_missing_model_keeps_preview_and_reports_error(self):
        import time

        service = Mock()
        pipeline = Pipeline(
            AppSettings(), AISettings(mode="pretrained", pose_weights="models/missing-test.pt"),
            CameraReader("cam"), service,
        )
        try:
            packet = FramePacket("cam", "fixture", 0, 0, "", np.zeros((100, 100, 3), np.uint8))
            pipeline.reset_session("fixture")
            pipeline.start()
            pipeline.reader.latest_frame.replace(packet)
            deadline = time.monotonic() + 1.0
            while pipeline.latest_jpeg.get()[0] is None and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertEqual(pipeline.get_ai_status()["state"], "ERROR")
            self.assertTrue(pipeline.latest_jpeg.get()[0])
            service.create_once.assert_not_called()
        finally:
            pipeline.stop()

    def test_mock_is_excluded_from_confirmation(self):
        service = Mock()
        pipeline = Pipeline(AppSettings(), AISettings(mode="mock"), CameraReader("cam"), service)
        try:
            packet = FramePacket("cam", "fixture", 0, 0, "", np.zeros((100, 100, 3), np.uint8))
            with patch.object(pipeline._state_machine, "update") as update:
                pipeline._process_packet(packet)
            update.assert_not_called()
            service.create_once.assert_not_called()
        finally:
            pipeline.stop()


if __name__ == "__main__":
    unittest.main()
