from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
from typing import Any


METRIC_PAIRS: dict[str, tuple[str, str]] = {
    "capture_to_infer_ms": ("t_capture_ms", "t_infer_done_ms"),
    "onset_to_confirmed_ms": ("t_onset_ms", "t_confirmed_ms"),
    "confirmed_to_fcm_accepted_ms": ("t_confirmed_ms", "t_fcm_accepted_ms"),
    "confirmed_to_app_received_ms": ("t_confirmed_ms", "t_app_received_ms"),
}


def _percentile(sorted_values: list[float], p: float) -> float:
    if not sorted_values:
        raise ValueError("Cannot compute percentile of empty list")
    if len(sorted_values) == 1:
        return round(sorted_values[0], 2)
    rank = (p / 100.0) * (len(sorted_values) - 1)
    lo = math.floor(rank)
    hi = math.ceil(rank)
    if lo == hi:
        return round(sorted_values[lo], 2)
    frac = rank - lo
    val = sorted_values[lo] + frac * (sorted_values[hi] - sorted_values[lo])
    return round(val, 2)


def _to_float(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        f = float(val)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def summarize_latency(
    samples: list[dict[str, Any]],
    max_plausible_ms: float = 120_000.0,
) -> dict[str, Any]:
    """Compute p50/p95 latencies per stage while rejecting clock skew and separating accepted vs received."""
    summary: dict[str, Any] = {
        "total_samples": len(samples),
        "metrics": {},
    }

    for metric_name, (start_key, end_key) in METRIC_PAIRS.items():
        valid_values: list[float] = []
        rejected_clock_skew = 0
        missing_count = 0

        for row in samples:
            if row.get("clock_synced") is False and metric_name == "confirmed_to_app_received_ms":
                rejected_clock_skew += 1
                continue

            direct = _to_float(row.get(metric_name))
            if direct is not None:
                delta = direct
            else:
                t_start = _to_float(row.get(start_key))
                t_end = _to_float(row.get(end_key))
                if t_start is None or t_end is None:
                    missing_count += 1
                    continue
                delta = t_end - t_start

            if delta < 0.0 or delta > max_plausible_ms:
                rejected_clock_skew += 1
                continue
            valid_values.append(delta)

        valid_values.sort()
        if not valid_values:
            summary["metrics"][metric_name] = {
                "status": "insufficient_data",
                "valid_count": 0,
                "rejected_clock_skew": rejected_clock_skew,
                "missing_count": missing_count,
                "p50_ms": None,
                "p95_ms": None,
                "min_ms": None,
                "max_ms": None,
            }
        else:
            summary["metrics"][metric_name] = {
                "status": "ok",
                "valid_count": len(valid_values),
                "rejected_clock_skew": rejected_clock_skew,
                "missing_count": missing_count,
                "p50_ms": _percentile(valid_values, 50.0),
                "p95_ms": _percentile(valid_values, 95.0),
                "min_ms": round(valid_values[0], 2),
                "max_ms": round(valid_values[-1], 2),
            }

    return summary


def load_samples(path: str | Path) -> list[dict[str, Any]]:
    p = Path(path)
    if p.suffix.lower() == ".csv":
        with p.open("r", encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))
    if p.suffix.lower() == ".jsonl":
        return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
    data = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data
    raise ValueError("Unsupported JSON format: expected list of sample dicts")


def main() -> None:
    parser = argparse.ArgumentParser(description="Summarize FallGuard E2E latency measurements")
    parser.add_argument("--input", required=True, help="Path to CSV, JSON, or JSONL samples file")
    parser.add_argument("--output", help="Optional path to write JSON summary")
    args = parser.parse_args()

    samples = load_samples(args.input)
    report = summarize_latency(samples)
    out_text = json.dumps(report, indent=2, ensure_ascii=False)
    print(out_text)
    if args.output:
        Path(args.output).write_text(out_text, encoding="utf-8")


if __name__ == "__main__":
    main()
