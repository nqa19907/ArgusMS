"""Replay annotated validation or held-out clips using the runtime detector."""

from __future__ import annotations

import argparse
import copy
import csv
from datetime import datetime, timezone
import json
import math
from pathlib import Path
from collections import defaultdict, deque
from itertools import groupby

import numpy as np

from backend.ai.buffer import PoseSample, PoseWindow
from backend.ai.pose import TrackedPose, artifact_hash
from backend.ai.factory import config_fingerprint, create_detector, load_settings
from backend.ai.state_machine import FallStateMachine
from backend.contracts import DetectionUpdate, FramePacket
from evaluation.extract import FrameSource, extract_clip, label_at, read_intervals
from evaluation.manifest import project_path, read_manifest, validate_groups


NEGATIVE = {"adl", "hard_negative", "lying", "occlusion"}
MATCHING_GRACE_SECONDS = 5


def evaluate_windows(rows):
    """Score valid pose windows with known fall or negative labels."""
    counts = dict(tp=0, fp=0, fn=0, tn=0)
    for label, predicted in rows:
        if label == "fall":
            counts["tp" if predicted else "fn"] += 1
        elif label in NEGATIVE:
            counts["fp" if predicted else "tn"] += 1
    tp, fp, fn, tn = (counts[key] for key in ("tp", "fp", "fn", "tn"))
    total = tp + fp + fn + tn
    metrics = rates(tp, fp, fn)
    specificity = tn / (tn + fp) if tn + fp else None
    recall = metrics["recall"]
    return {
        **counts, **metrics,
        "accuracy": (tp + tn) / total if total else None,
        "specificity": specificity,
        "balanced_accuracy": (recall + specificity) / 2
        if recall is not None and specificity is not None else None,
    }


def rates(tp, fp, fn):
    return {
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
    }


def replay_events(detector, record, intervals, settings, *, time_range=None):
    detector.reset()
    machine = FallStateMachine(settings)
    events, predictions, timings = [], [], []
    timestamps = record.get("timestamps_path")
    with FrameSource(project_path(record["path"]), fps=float(record["fps"]) if record["fps"] else None,
                     timestamps_path=project_path(timestamps) if timestamps else None) as source:
        for frame_id, timestamp, image in source:
            if time_range is not None:
                start, end = time_range
                if timestamp < start:
                    continue
                if timestamp >= end:
                    break
            packet = FramePacket(record["camera_id"], record["clip_id"], frame_id,
                                 timestamp, "", image)
            update = detector.process(packet)
            if update.is_test:
                continue
            timings.append(update.inference_ms)
            label = label_at(timestamp, intervals)
            predictions.extend(
                (label, candidate.low_posture and candidate.onset_observed)
                for candidate in update.candidates if candidate.valid_pose
            )
            events.extend(t.timestamp for t in machine.update(update, timestamp) if t.just_confirmed)
        if not timings:
            raise ValueError(f"No real inference frames for {record['clip_id']}")
        duration = timestamp + (1 / source.fps if source.fps else 0)
    if time_range is None and any(interval["end_s"] > duration + 1e-6 for interval in intervals):
        raise ValueError(f"Annotation extends beyond clip {record['clip_id']}")
    return events, predictions, timings, duration


def replay_cache(detector, record, intervals, settings, path):
    """Reconstruct exactly the sampled windows recorded by extract_clip."""
    machine = FallStateMachine(settings)
    events, predictions = [], []
    histories = defaultdict(deque)
    expected = detector.buffer.window_samples
    minimum = detector.buffer.min_valid_window_fraction
    camera, clip = record["camera_id"], record["clip_id"]
    with np.load(path, allow_pickle=False) as cache:
        frames, times, tracks, segments, starts, labels, joints, valid, boxes, heights, widths = (
            cache[key] for key in ("frame_ids", "timestamps", "track_ids", "segment_ids",
                                   "window_start", "labels", "keypoints", "valid_keypoints",
                                   "bboxes", "image_heights", "image_widths")
        )
        for frame, group in groupby(range(len(frames)), key=frames.__getitem__):
            candidates = []
            active = set()
            for row in group:
                timestamp = float(times[row])
                track, segment = int(tracks[row]), int(segments[row])
                if track < 0:
                    continue
                key = (track, segment)
                active.add(key)
                history = histories[key]
                pose = None
                if np.isfinite(boxes[row]).all() or valid[row].any():
                    pose = TrackedPose(track, boxes[row], 0, joints[row], valid[row])
                history.append(PoseSample(int(frame), timestamp, int(heights[row]), pose, int(widths[row])))
                while history[0].timestamp < starts[row]:
                    history.popleft()
                window = PoseWindow(camera, clip, track, segment, tuple(history), expected, minimum,
                                    detector.buffer.sample_hz)
                candidate = detector.scorer.score(window)
                if candidate is not None:
                    candidates.append(candidate)
                    if candidate.valid_pose:
                        predictions.append((labels[row], candidate.low_posture and candidate.onset_observed))
            for key in histories.keys() - active:
                del histories[key]
            update = DetectionUpdate(camera, clip, int(frame), tuple(candidates), 0, detector.model_id)
            events.extend(t.timestamp for t in machine.update(update, timestamp) if t.just_confirmed)
        duration = float(cache["duration_seconds"])
        timings = cache["pose_inference_ms"].tolist()
    if any(interval["end_s"] > duration + 1e-6 for interval in intervals):
        raise ValueError(f"Annotation extends beyond clip {clip}")
    return events, predictions, timings, duration


def summarize(events, intervals, duration):
    falls = [i for i in intervals if i["label"] == "fall"]
    matched, latencies = set(), []
    fp = duplicates = adl_fp = 0
    for timestamp in sorted(events):
        eligible = [i for i, fall in enumerate(falls)
                    if fall["onset_s"] <= timestamp <= fall["impact_s"] + MATCHING_GRACE_SECONDS]
        available = [i for i in eligible if i not in matched]
        if available:
            index = min(available, key=lambda i: falls[i]["impact_s"])
            matched.add(index)
            latencies.append(timestamp - falls[index]["onset_s"])
        elif eligible:
            duplicates += 1
        else:
            fp += 1
            adl_fp += label_at(timestamp, intervals) in NEGATIVE
    return {
        "tp": len(matched), "fp": fp, "fn": len(falls) - len(matched),
        "duplicates": duplicates, "negative_alerts": adl_fp, "duration_seconds": duration,
        "negative_seconds": sum(i["end_s"] - i["onset_s"] for i in intervals if i["label"] in NEGATIVE),
        "confirmed_timestamps_seconds": sorted(events),
        "onset_to_confirmation_seconds": latencies,
    }


def timing(values):
    return {"count": len(values), "p50": float(np.percentile(values, 50)) if values else None,
            "p95": float(np.percentile(values, 95)) if values else None}


def evaluate(records, annotations, settings, cache_dir=None, *, cases=()):
    per_clip, per_case = {}, {}
    cases_by_clip = defaultdict(list)
    for case in cases:
        cases_by_clip[case["clip_id"]].append(case)
    windows, inference, delays = [], [], []
    detector = create_detector(settings)
    try:
        if cache_dir is not None:
            model_hash = artifact_hash(settings.get("pose_weights", "models/yolo11n-pose.pt"))
        for record in records:
            clip_id = record["clip_id"]
            intervals = annotations[clip_id]
            if cache_dir is None:
                result = replay_events(detector, record, intervals, settings)
            else:
                path = cache_dir / f"{clip_id}.npz"
                extract_clip(record, detector.estimator, settings, output=path,
                             model_hash=model_hash, intervals=intervals)
                result = replay_cache(detector, record, intervals, settings, path)
            events, predictions, timings, duration = result
            per_clip[clip_id] = summarize(events, intervals, duration)
            for case in cases_by_clip[clip_id]:
                start, end = case["time_range"]
                if end > duration + 1e-6:
                    raise ValueError(f"Case extends beyond clip: {case['case_id']}")
                if case["scenario"] == "already_lying_at_start":
                    confirmed, _, _, _ = replay_events(detector, record, intervals, settings,
                                                       time_range=(start, end))
                else:
                    confirmed = [timestamp for timestamp in events if start <= timestamp < end]
                per_case[case["case_id"]] = {
                    "clip_id": clip_id, "scenario": case["scenario"], "interval_seconds": [start, end],
                    "expected": case["expected"], "confirmed_timestamps_seconds": confirmed,
                    "passed": len(confirmed) == int(case["expected"] == "one_fall_confirmed"),
                }
            windows.extend(predictions)
            inference.extend(timings)
            delays.extend(per_clip[clip_id]["onset_to_confirmation_seconds"])
        model_id = detector.model_id
    finally:
        detector.close()
    totals = {key: sum(clip[key] for clip in per_clip.values()) for key in (
        "tp", "fp", "fn", "duplicates", "negative_alerts", "duration_seconds", "negative_seconds"
    )}
    negative_seconds = totals["negative_seconds"]
    return {
        "model_id": model_id, "config": settings,
        "config_sha256": config_fingerprint(settings),
        "clip_count": len(records), "events": {
            **totals, **rates(totals["tp"], totals["fp"], totals["fn"]),
            "false_alarms_per_negative_hour": totals["negative_alerts"] * 3600 / negative_seconds
            if negative_seconds else None,
        },
        "windows": evaluate_windows(windows), "inference_ms": timing(inference),
        "inference_scope": "pose_only_from_cache" if cache_dir is not None else "full_runtime",
        "onset_to_confirmation_seconds": timing(delays), "clips": per_clip, "cases": per_case,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", default="data/manifests/clips.csv")
    parser.add_argument("--labels", default="data/labels/intervals.csv")
    parser.add_argument("--splits", default="data/splits.json")
    parser.add_argument("--cases", default="evaluation/cases.csv")
    parser.add_argument("--config", default="configs/ai.yaml")
    parser.add_argument("--split", choices=("val", "test"), default="val")
    parser.add_argument("--sweep", action="append", default=[], metavar="THRESHOLD=VALUE")
    parser.add_argument("--baseline-report", type=Path, help="Prior measured report for the same split and clips")
    parser.add_argument("--output", type=Path, help="Defaults to evaluation/validation.json for val")
    parser.add_argument("--cache-dir", type=Path, help="Resume/replay extracted pose caches, e.g. data/features")
    args = parser.parse_args()
    if args.split == "test" and args.sweep:
        parser.error("Threshold sweeps are restricted to validation")
    records = read_manifest(args.manifest)
    if not records:
        parser.error("No verified clips in manifest. No metrics were computed.")
    splits = json.loads(project_path(args.splits).read_text(encoding="utf-8-sig"))
    validate_groups(records, splits)
    clip_ids = {row["clip_id"]: row["group_id"] for row in records}
    cases, case_ids = [], set()
    with project_path(args.cases).open(encoding="utf-8-sig", newline="") as stream:
        for case in csv.DictReader(stream):
            if case["split"] not in {"val", "test"} or clip_ids.get(case["clip_id"]) not in splits[
                f"{case['split']}_groups"
            ]:
                parser.error(f"Case has unknown clip or mismatched split: {case['case_id']}")
            try:
                start, end = map(float, case["interval"].split("-"))
            except (AttributeError, ValueError):
                parser.error(f"Invalid case interval: {case['case_id']}")
            if (not math.isfinite(end) or not 0 <= start < end or case["case_id"] in case_ids
                    or case["expected"] not in {"one_fall_confirmed", "no_fall_confirmed"}):
                parser.error(f"Invalid or duplicate case: {case['case_id']}")
            case_ids.add(case["case_id"])
            if case["split"] == args.split:
                cases.append({**case, "time_range": (start, end), "scenario": case.get("scenario", "")})
    intervals = read_intervals(args.labels, set(clip_ids))
    records = [row for row in records if row["group_id"] in splits[f"{args.split}_groups"]]
    annotations = {row["clip_id"]: [i for i in intervals if i["clip_id"] == row["clip_id"]] for row in records}
    if not all(annotations.values()):
        parser.error("Every evaluated clip must have verified labels")
    settings = load_settings(args.config)
    settings["mode"] = "pretrained"
    variants = [settings]
    for entry in args.sweep:
        key, _, value = entry.partition("=")
        if key != "confirmation_seconds" and key not in settings.get("thresholds", {}):
            parser.error(f"Unknown threshold or missing value: {entry}")
        variant = copy.deepcopy(settings)
        target = variant if key == "confirmation_seconds" else variant["thresholds"]
        try:
            target[key] = float(value)
        except ValueError:
            parser.error(f"Expected a numeric value: {entry}")
        variants.append(variant)
    cache_dir = project_path(args.cache_dir) if args.cache_dir else None
    runs = [evaluate(records, annotations, variant, cache_dir, cases=cases) for variant in variants]
    best = None
    if args.split == "val" and runs[0]["events"]["tp"] + runs[0]["events"]["fn"] and runs[0]["events"]["negative_seconds"]:
        best = max(range(len(runs)), key=lambda i: (
            runs[i]["events"]["f1"], -runs[i]["events"]["duplicates"], -runs[i]["events"]["fp"]
        ))
    report = {"status": "measured", "measured_at_utc": datetime.now(timezone.utc).isoformat(),
              "split": args.split, "groups": splits[f"{args.split}_groups"],
              "matching_grace_seconds": MATCHING_GRACE_SECONDS, "selected_run": best, "runs": runs}
    if args.baseline_report:
        prior = json.loads(project_path(args.baseline_report).read_text(encoding="utf-8-sig"))
        if (prior.get("status") != "measured" or prior.get("split") != args.split
                or set(prior.get("groups", ())) != set(report["groups"])
                or prior.get("matching_grace_seconds") != MATCHING_GRACE_SECONDS):
            parser.error("Baseline must use the same split, groups and event tolerance")
        baseline = prior["runs"][prior["selected_run"] if prior["selected_run"] is not None else 0]
        current = runs[0]
        if (set(baseline["clips"]) != set(current["clips"])
                or any(baseline["events"][key] != current["events"][key]
                       for key in ("duration_seconds", "negative_seconds"))
                or baseline["events"]["tp"] + baseline["events"]["fn"]
                != current["events"]["tp"] + current["events"]["fn"]):
            parser.error("Baseline must have the same clips, durations and number of annotated falls")
        report["baseline"] = baseline
    result = json.dumps(report, indent=2, allow_nan=False)
    output = args.output or (Path("evaluation/validation.json") if args.split == "val" else None)
    if output:
        project_path(output).write_text(result + "\n", encoding="utf-8", newline="\n")
    print(result)


if __name__ == "__main__":
    main()
