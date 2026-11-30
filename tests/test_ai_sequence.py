"""Temporal regression cases for pretrained fall scoring."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import numpy as np

from backend.ai.features import InvalidPoseWindow, extract_kinematics, from_pose_window, normalize_window
from backend.ai.pose import TrackedPose
from backend.ai.pretrained import PretrainedDetector
from backend.ai.state_machine import FallStateMachine
from backend.camera.reader import CameraReader
from backend.config import AISettings, AppSettings, load_settings
from backend.contracts import FramePacket
from backend.pipeline import Pipeline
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
        return [self.pose]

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

    def feed(self, kind, count, gap=0.1):
        self.estimator.pose = observation(kind)
        states = []
        for index in range(count):
            self.clock += gap if index == 0 else 0.1
            packet = FramePacket("camera", "session", self.frame_id, self.clock, "", self.image)
            self.frame_id += 1
            update = self.detector.process(packet)
            states.extend(t.state for t in self.machine.update(update, self.clock))
        return states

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
        self.assertEqual(self.feed("lying", 901).count("CONFIRMED"), 1)
        self.assertIn("RECOVERY", self.feed("standing", 31))
        self.assertEqual(self.feed("lying", 22).count("CONFIRMED"), 1)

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
        states = self.feed("lying", 50, gap=0.5)
        self.assertIn("UNKNOWN", states)
        self.assertNotIn("CONFIRMED", states)

    def test_same_low_box_can_confirm_after_torso_is_lost(self):
        self.machine = FallStateMachine({"confirmation_seconds": 0.1})
        self.feed("standing", 35)
        self.assertIn("SUSPECTED", self.feed("lying", 1))
        self.estimator.pose = replace(observation("occluded"), bbox_xyxy=observation("lying").bbox_xyxy)
        self.clock += 0.1
        packet = FramePacket("camera", "session", self.frame_id, self.clock, "", self.image)
        update = self.detector.process(packet)
        self.assertFalse(update.candidates[0].valid_pose)
        self.assertEqual(self.machine.update(update, self.clock)[0].state, "CONFIRMED")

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

        with TemporaryDirectory() as folder:
            source = Path(folder) / "source"
            source.touch()
            output = Path(folder) / "fixture.npz"
            clip = {"clip_id": "fixture", "path": str(source), "camera_id": "cam", "fps": "8"}
            with patch("evaluation.extract.FrameSource", Source), patch("evaluation.evaluate.FrameSource", Source):
                extract_clip(clip, estimator, {}, output=output, model_hash="fixture", intervals=intervals)
                direct = replay_events(self.detector, clip, intervals, {})
            cached = replay_cache(self.detector, clip, intervals, {}, output)
        self.assertEqual(direct[0], [3.375])
        self.assertEqual(direct[:2], cached[:2])
        self.assertEqual(direct[3], cached[3])

    def test_event_matching_counts_duplicates_and_unmatched(self):
        falls = [{"label": "fall", "onset_s": 1, "impact_s": 2, "end_s": 6}]
        result = summarize([3, 4, 10], falls, 12)
        self.assertEqual((result["tp"], result["fp"], result["fn"], result["duplicates"]), (1, 1, 0, 1))


class BackendPipelineTests(unittest.TestCase):
    def test_pretrained_confirms_once_with_frame_timestamps(self):
        _, settings = load_settings()
        settings.confirmation_seconds = 2.0
        self.assertTrue(settings.pose_weights_sha256)
        self.assertEqual(settings.thresholds["torso_angle_degrees"], 60)
        estimator = FakeEstimator()
        service = Mock()
        status = Mock()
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
            self.assertEqual(pipeline.get_ai_status()["state"], "READY")
            states = [call.args[0]["ai"]["fall_state"] for call in status.call_args_list
                      if call.args[0]["type"] == "ai.status"]
            self.assertIn("SUSPECTED", states)
            self.assertIn("CONFIRMED", states)
            self.assertLess(states.index("SUSPECTED"), states.index("CONFIRMED"))
        finally:
            pipeline.stop()

    def test_missing_model_keeps_preview_and_reports_error(self):
        service = Mock()
        pipeline = Pipeline(
            AppSettings(), AISettings(mode="pretrained", pose_weights="models/missing-test.pt"),
            CameraReader("cam"), service,
        )
        try:
            packet = FramePacket("cam", "fixture", 0, 0, "", np.zeros((100, 100, 3), np.uint8))
            pipeline.reset_session("fixture")
            pipeline._process_packet(packet)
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
