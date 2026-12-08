from __future__ import annotations

from scripts.measure_e2e import summarize_latency


def test_summarize_latency_p50_p95_and_clock_skew_rejection():
    samples = [
        {
            "t_capture_ms": 1000,
            "t_infer_done_ms": 1080,
            "t_onset_ms": 1000,
            "t_confirmed_ms": 3200,
            "t_fcm_accepted_ms": 3500,
            "t_app_received_ms": 4100,
            "clock_synced": True,
        },
        {
            "t_capture_ms": 2000,
            "t_infer_done_ms": 2100,
            "t_onset_ms": 2000,
            "t_confirmed_ms": 4500,
            "t_fcm_accepted_ms": 4900,
            "t_app_received_ms": 5700,
            "clock_synced": True,
        },
        {
            "t_capture_ms": 3000,
            "t_infer_done_ms": 3090,
            "t_onset_ms": 3000,
            "t_confirmed_ms": 5100,
            "t_fcm_accepted_ms": 5400,
            "t_app_received_ms": 4900,
            "clock_synced": False,
        },
    ]
    report = summarize_latency(samples)
    m = report["metrics"]

    assert m["capture_to_infer_ms"]["valid_count"] == 3
    assert m["capture_to_infer_ms"]["p50_ms"] == 90.0

    assert m["confirmed_to_fcm_accepted_ms"]["valid_count"] == 3
    assert m["confirmed_to_app_received_ms"]["valid_count"] == 2
    assert m["confirmed_to_app_received_ms"]["rejected_clock_skew"] == 1
    assert m["confirmed_to_app_received_ms"]["p50_ms"] == 1050.0


def test_summarize_latency_empty_returns_insufficient_data():
    report = summarize_latency([])
    assert report["total_samples"] == 0
    for stats in report["metrics"].values():
        assert stats["status"] == "insufficient_data"
        assert stats["p50_ms"] is None
