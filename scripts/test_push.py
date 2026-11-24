from __future__ import annotations

import argparse
import sys
from backend.alerts.fcm import FcmSender
from backend.config import load_settings
from backend.contracts import PushEndpoint
from backend.storage import Storage


def main() -> int:
    parser = argparse.ArgumentParser(description="Send a standalone FCM smoke test notification")
    parser.add_argument("--device-id", required=True, help="Target device_id from SQLite devices table")
    parser.add_argument("--silent", action="store_true", help="Force silent channel (fall_silent_v1)")
    args = parser.parse_args()

    app_settings, _ = load_settings()
    storage = Storage(app_settings.sqlite_path)
    device = storage.get_device(args.device_id)
    if device is None:
        print(f"Device not found: {args.device_id}")
        return 1
    if not device["active"]:
        print(f"Device is revoked/inactive: {args.device_id}")
        return 1
    if not device["push_value"]:
        print(f"Device has no registered FCM token (push_value is empty): {args.device_id}")
        return 1

    sender = FcmSender(ttl_seconds=app_settings.event_ttl_seconds)
    endpoint = PushEndpoint(
        kind=device["push_kind"] or "fcm_token",
        value=device["push_value"],
    )
    sound_enabled = False if args.silent else bool(device["sound_enabled"])
    res = sender.send_test(
        endpoint=endpoint,
        installation_id=storage.get_installation_id(),
        camera_id=app_settings.camera_id,
        sound_enabled=sound_enabled,
    )
    print(f"Outcome: {res.outcome} | Message ID: {res.message_id} | Error: {res.error}")
    return 0 if res.outcome == "accepted" else 2


if __name__ == "__main__":
    sys.exit(main())
