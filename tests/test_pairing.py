from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from fastapi.testclient import TestClient
from backend.config import AISettings, AppSettings
from backend.contracts import utc_now
from backend.main import create_app
from backend.storage import PairingError, Storage


def test_expired_pairing_code(tmp_path):
    storage = Storage(tmp_path / "pair_exp.db")
    t0 = utc_now()
    code, _, inst_id = storage.create_pairing_code(ttl_seconds=10, now_dt=t0)

    try:
        storage.claim_code(code, inst_id, "Phone", now_dt=t0 + timedelta(seconds=15))
        assert False, "Expected expired PairingError"
    except PairingError as exc:
        assert exc.status_code == 410


def test_concurrent_claim_only_one_succeeds(tmp_path):
    storage = Storage(tmp_path / "pair_race.db")
    code, _, inst_id = storage.create_pairing_code(ttl_seconds=120)

    def attempt(idx: int):
        try:
            storage.claim_code(code, inst_id, f"Phone-{idx}")
            return 201
        except PairingError as exc:
            return exc.status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(attempt, range(6)))

    assert results.count(201) == 1
    assert results.count(409) == 5


def test_revoke_blocks_protected_routes_and_ws(tmp_path):
    app_cfg = AppSettings(sqlite_path=str(tmp_path / "pair_rev.db"), rtsp_url="")
    ai_cfg = AISettings(mode="mock")
    app = create_app(app_settings=app_cfg, ai_settings=ai_cfg)

    with TestClient(app) as client:
        code, _, inst_id = app.state.storage.create_pairing_code(120)
        res = client.post(
            "/api/v1/pairing/claim",
            json={"pairing_code": code, "expected_installation_id": inst_id, "client_label": "SV3"},
        )
        assert res.status_code == 201
        dev_id = res.json()["device_id"]
        secret = res.json()["device_secret"]
        headers = {"Authorization": f"Bearer {secret}"}

        assert client.get("/api/v1/status", headers=headers).status_code == 200
        assert app.state.storage.revoke_device(dev_id) is True

        assert client.get("/api/v1/status", headers=headers).status_code == 401
        assert client.get("/api/v1/preview.jpg", headers=headers).status_code == 401
        assert client.get("/api/v1/events", headers=headers).status_code == 401


def test_claim_rate_limit_returns_429(tmp_path):
    app_cfg = AppSettings(sqlite_path=str(tmp_path / "pair_429.db"), rtsp_url="")
    ai_cfg = AISettings(mode="mock")
    app = create_app(app_settings=app_cfg, ai_settings=ai_cfg, claim_rate_limit=2)

    with TestClient(app) as client:
        body = {"pairing_code": "bad", "expected_installation_id": "inst-x", "client_label": "X"}
        assert client.post("/api/v1/pairing/claim", json=body).status_code == 400
        assert client.post("/api/v1/pairing/claim", json=body).status_code == 400
        assert client.post("/api/v1/pairing/claim", json=body).status_code == 429
