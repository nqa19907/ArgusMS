from __future__ import annotations

import argparse
from urllib.parse import urlencode
from backend.config import load_settings
from backend.storage import Storage


def create_pairing(storage: Storage, base_url: str, ttl_seconds: int = 120) -> dict:
    clean_base = base_url.strip().rstrip("/")
    code, expires_at, inst_id = storage.create_pairing_code(ttl_seconds=ttl_seconds)
    query = urlencode({"server": clean_base, "code": code, "installation": inst_id})
    link = f"fallguard://pair?{query}"
    return {
        "link": link,
        "code": code,
        "expires_at": expires_at,
        "installation_id": inst_id,
    }


def claim_pairing(
    storage: Storage,
    pairing_code: str,
    expected_installation_id: str,
    client_label: str = "",
) -> dict:
    device_id, device_secret, inst_id = storage.claim_code(
        pairing_code=pairing_code,
        expected_installation_id=expected_installation_id,
        client_label=client_label,
    )
    return {
        "device_id": device_id,
        "device_secret": device_secret,
        "installation_id": inst_id,
    }


def revoke_device(storage: Storage, device_id: str) -> bool:
    return storage.revoke_device(device_id)


def main() -> None:
    parser = argparse.ArgumentParser(description="FallGuard local pairing CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_create = sub.add_parser("create", help="Create one-time pairing link")
    p_create.add_argument("--base-url", required=True, help="LAN base URL, e.g. http://192.168.1.20:8000")
    p_create.add_argument("--ttl", type=int, default=120, help="TTL in seconds (default: 120)")

    p_revoke = sub.add_parser("revoke", help="Revoke an existing paired device")
    p_revoke.add_argument("--device-id", required=True)

    sub.add_parser("list", help="List paired devices")

    args = parser.parse_args()
    app_settings, _ = load_settings()
    storage = Storage(app_settings.sqlite_path)

    if args.cmd == "create":
        info = create_pairing(storage, args.base_url, ttl_seconds=args.ttl)
        print("Pairing link (valid until", info["expires_at"], "):")
        print(info["link"])
    elif args.cmd == "revoke":
        ok = revoke_device(storage, args.device_id)
        print("Revoked:" if ok else "Not found or already revoked:", args.device_id)
    elif args.cmd == "list":
        for d in storage.list_devices():
            has_push = bool(d["push_value"])
            print(
                f"{d['device_id']} | label={d['client_label']!r} | active={d['active']} "
                f"| push_registered={has_push} | sound={d['sound_enabled']}"
            )


if __name__ == "__main__":
    main()
