"""Temporal regression cases for pretrained fall scoring."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from backend.ai.features import InvalidPoseWindow, extract_kinematics, from_pose_window, normalize_window
from backend.ai.pose import TrackedPose
from backend.ai.pretrained import PretrainedDetector
from backend.ai.state_machine import FallStateMachine
from backend.contracts import FramePacket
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

    def test_no_repeat_and_recovery(self):
        self.assertNotIn("CONFIRMED", self.feed("lying", 50))
        self.feed("standing", 35)
        self.assertEqual(self.feed("lying", 901).count("CONFIRMED"), 1)
        self.assertIn("RECOVERY", self.feed("standing", 31))
        self.assertEqual(self.feed("lying", 22).count("CONFIRMED"), 1)

    def test_gap_resets(self):
        self.feed("standing", 35)
        self.assertIn("SUSPECTED", self.feed("lying", 15))
        states = self.feed("lying", 50, gap=0.5)
        self.assertIn("UNKNOWN", states)
        self.assertNotIn("CONFIRMED", states)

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
        frames = [(i, i / 10, np.full((100, 100, 3), i >= 35, np.uint8)) for i in range(65)]
        estimator = self.estimator
        estimator.estimate = lambda image: [observation("lying" if image[0, 0, 0] else "standing")]
        intervals = [{"clip_id": "fixture", "label": "fall", "onset_s": 3.4,
                      "impact_s": 3.5, "end_s": 6.0}]

        class Source:
            fps = 10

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
            clip = {"clip_id": "fixture", "path": str(source), "camera_id": "cam", "fps": "10"}
            with patch("evaluation.extract.FrameSource", Source), patch("evaluation.evaluate.FrameSource", Source):
                extract_clip(clip, estimator, {}, output=output, model_hash="fixture", intervals=intervals)
                direct = replay_events(self.detector, clip, intervals, {})
            cached = replay_cache(self.detector, clip, intervals, {}, output)
        self.assertEqual(direct[0], [5.5])
        self.assertEqual(direct[:2], cached[:2])
        self.assertEqual(direct[3], cached[3])

    def test_event_matching_counts_duplicates_and_unmatched(self):
        falls = [{"label": "fall", "onset_s": 1, "impact_s": 2, "end_s": 6}]
        result = summarize([3, 4, 10], falls, 12)
        self.assertEqual((result["tp"], result["fp"], result["fn"], result["duplicates"]), (1, 1, 0, 1))


if __name__ == "__main__":
    unittest.main()
