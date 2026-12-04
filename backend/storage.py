from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import secrets
import sqlite3
import threading
import uuid
from backend.contracts import SCHEMA_VERSION, parse_utc_iso, utc_now, utc_now_iso


class PairingError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def hash_secret(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class Storage:
    def __init__(
        self,
        db_path: str | Path = "runtime/fallguard.db",
        schema_path: str | Path | None = None,
        max_events_retained: int = 100,
        event_retention_days: int = 7,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.schema_path = Path(schema_path) if schema_path else Path(__file__).with_name("schema.sql")
        self.max_events_retained = max_events_retained
        self.event_retention_days = event_retention_days
        self._write_lock = threading.RLock()
        self._init_db()

    def open_db(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        try:
            conn.execute("PRAGMA journal_mode = WAL;")
        except sqlite3.DatabaseError:
            pass
        return conn

    def _init_db(self) -> None:
        ddl = self.schema_path.read_text(encoding="utf-8")
        with self._write_lock:
            conn = self.open_db()
            try:
                # Preserve existing installations, devices and events from the models schema.
                legacy = any(
                    row["name"] == "singleton_id"
                    for row in conn.execute("PRAGMA table_info(installation)")
                )
                upgrade = legacy and not any(
                    row["name"] == "id"
                    for row in conn.execute("PRAGMA table_info(outbox)")
                )
                changes = """
                    ALTER TABLE devices ADD COLUMN created_at TEXT NOT NULL DEFAULT '';
                    UPDATE devices SET created_at = updated_at;
                    ALTER TABLE events ADD COLUMN camera_id TEXT NOT NULL DEFAULT 'living_room';
                    UPDATE events SET camera_id = COALESCE(json_extract(payload_json, '$.camera_id'), 'living_room');
                    ALTER TABLE outbox RENAME TO outbox_legacy;
                """ if upgrade else ""
                conn.executescript("BEGIN IMMEDIATE;\n" + changes + ddl)
                if upgrade:
                    conn.execute("""
                        INSERT INTO outbox
                            (event_id, device_id, state, attempts, next_attempt_at, expires_at,
                             last_error, created_at, updated_at)
                        SELECT o.event_id, o.device_id, o.state, o.attempts, o.next_attempt_at,
                               o.expires_at, o.last_error, e.created_at, o.next_attempt_at
                        FROM outbox_legacy o
                        JOIN events e ON e.event_id = o.event_id
                        JOIN devices d ON d.device_id = o.device_id
                    """)
                    conn.execute("DROP TABLE outbox_legacy")
                row = conn.execute("SELECT id FROM installation LIMIT 1").fetchone()
                if row is None:
                    inst_id = f"inst-{uuid.uuid4().hex[:10]}"
                    conn.execute(
                        "INSERT INTO installation (id, created_at, schema_version) VALUES (?, ?, ?)",
                        (inst_id, utc_now_iso(), SCHEMA_VERSION),
                    )
                conn.execute("COMMIT")
            except Exception:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise
            finally:
                conn.close()

    def get_installation_id(self) -> str:
        conn = self.open_db()
        try:
            row = conn.execute("SELECT id FROM installation LIMIT 1").fetchone()
            assert row is not None
            return str(row["id"])
        finally:
            conn.close()

    def create_pairing_code(
        self,
        ttl_seconds: int = 120,
        now_dt: datetime | None = None,
    ) -> tuple[str, str, str]:
        now = now_dt or utc_now()
        code = secrets.token_urlsafe(32)
        expires_at = utc_now_iso(now + timedelta(seconds=ttl_seconds))
        inst_id = self.get_installation_id()
        with self._write_lock:
            conn = self.open_db()
            try:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(
                    "INSERT INTO pairing_codes (code_hash, expires_at, consumed_at) VALUES (?, ?, NULL)",
                    (hash_secret(code), expires_at),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()
        return code, expires_at, inst_id

    def claim_code(
        self,
        pairing_code: str,
        expected_installation_id: str,
        client_label: str = "",
        now_dt: datetime | None = None,
    ) -> tuple[str, str, str]:
        now = now_dt or utc_now()
        now_iso = utc_now_iso(now)
        code_clean = pairing_code.strip()
        if not code_clean:
            raise PairingError(400, "Missing pairing_code")

        inst_id = self.get_installation_id()
        if expected_installation_id.strip() != inst_id:
            raise PairingError(400, "Installation ID mismatch")

        code_h = hash_secret(code_clean)
        device_id = f"dev-{uuid.uuid4().hex[:10]}"
        device_secret = secrets.token_urlsafe(32)
        secret_h = hash_secret(device_secret)

        with self._write_lock:
            conn = self.open_db()
            try:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT code_hash, expires_at, consumed_at FROM pairing_codes WHERE code_hash = ?",
                    (code_h,),
                ).fetchone()
                if row is None:
                    conn.execute("ROLLBACK")
                    raise PairingError(400, "Invalid pairing code")
                if row["consumed_at"] is not None:
                    conn.execute("ROLLBACK")
                    raise PairingError(409, "Pairing code already consumed")
                if parse_utc_iso(row["expires_at"]) <= now:
                    conn.execute("ROLLBACK")
                    raise PairingError(410, "Pairing code expired")

                cur = conn.execute(
                    "UPDATE pairing_codes SET consumed_at = ? WHERE code_hash = ? AND consumed_at IS NULL",
                    (now_iso, code_h),
                )
                if cur.rowcount != 1:
                    conn.execute("ROLLBACK")
                    raise PairingError(409, "Pairing code already consumed")

                conn.execute(
                    """INSERT INTO devices
                    (device_id, secret_hash, client_label, active, push_kind, push_value, sound_enabled, created_at, updated_at)
                    VALUES (?, ?, ?, 1, NULL, NULL, 1, ?, ?)""",
                    (device_id, secret_h, client_label.strip()[:80], now_iso, now_iso),
                )
                conn.execute("COMMIT")
            except PairingError:
                raise
            except Exception:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise
            finally:
                conn.close()

        return device_id, device_secret, inst_id

    def verify_device_secret(self, raw_secret: str) -> dict | None:
        if not raw_secret:
            return None
        secret_h = hash_secret(raw_secret.strip())
        conn = self.open_db()
        try:
            row = conn.execute(
                """SELECT device_id, client_label, active, push_kind, push_value, sound_enabled
                FROM devices WHERE secret_hash = ? AND active = 1""",
                (secret_h,),
            ).fetchone()
            return dict(row) if row is not None else None
        finally:
            conn.close()

    def get_device(self, device_id: str) -> dict | None:
        conn = self.open_db()
        try:
            row = conn.execute(
                """SELECT device_id, client_label, active, push_kind, push_value, sound_enabled, created_at, updated_at
                FROM devices WHERE device_id = ?""",
                (device_id,),
            ).fetchone()
            return dict(row) if row is not None else None
        finally:
            conn.close()

    def list_devices(self, active_only: bool = False) -> list[dict]:
        conn = self.open_db()
        try:
            sql = (
                "SELECT device_id, client_label, active, push_kind, push_value, sound_enabled, created_at, updated_at "
                "FROM devices"
            )
            if active_only:
                sql += " WHERE active = 1"
            sql += " ORDER BY created_at DESC"
            return [dict(r) for r in conn.execute(sql).fetchall()]
        finally:
            conn.close()

    def revoke_device(self, device_id: str, now_dt: datetime | None = None) -> bool:
        now_iso = utc_now_iso(now_dt)
        with self._write_lock:
            conn = self.open_db()
            try:
                conn.execute("BEGIN IMMEDIATE")
                cur = conn.execute(
                    "UPDATE devices SET active = 0, updated_at = ? WHERE device_id = ? AND active = 1",
                    (now_iso, device_id),
                )
                conn.execute(
                    """UPDATE outbox SET state = 'failed', last_error = 'device_revoked', updated_at = ?
                    WHERE device_id = ? AND state = 'pending'""",
                    (now_iso, device_id),
                )
                conn.execute("COMMIT")
                return cur.rowcount > 0
            except Exception:
                conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()

    def update_device_push(
        self,
        device_id: str,
        push_kind: str | None,
        push_value: str | None,
        sound_enabled: bool,
        now_dt: datetime | None = None,
    ) -> bool:
        now_iso = utc_now_iso(now_dt)
        clean_val = push_value.strip() if push_value else None
        clean_kind = (push_kind or "fcm_token").strip() if clean_val else None
        with self._write_lock:
            conn = self.open_db()
            try:
                conn.execute("BEGIN IMMEDIATE")
                cur = conn.execute(
                    """UPDATE devices
                    SET push_kind = ?, push_value = ?, sound_enabled = ?, updated_at = ?
                    WHERE device_id = ? AND active = 1""",
                    (clean_kind, clean_val, 1 if sound_enabled else 0, now_iso, device_id),
                )
                conn.execute("COMMIT")
                return cur.rowcount > 0
            except Exception:
                conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()

    def clear_device_push(self, device_id: str, now_dt: datetime | None = None) -> bool:
        """Disable stale FCM token without revoking device pairing key."""
        now_iso = utc_now_iso(now_dt)
        with self._write_lock:
            conn = self.open_db()
            try:
                conn.execute("BEGIN IMMEDIATE")
                cur = conn.execute(
                    """UPDATE devices SET push_kind = NULL, push_value = NULL, updated_at = ?
                    WHERE device_id = ?""",
                    (now_iso, device_id),
                )
                conn.execute("COMMIT")
                return cur.rowcount > 0
            except Exception:
                conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()

    def save_camera_config(
        self,
        camera_id: str,
        source: str,
        protected_url: str,
        label: str = "",
        now_dt: datetime | None = None,
    ) -> None:
        now_iso = utc_now_iso(now_dt)
        with self._write_lock:
            conn = self.open_db()
            try:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(
                    """INSERT INTO camera_config (camera_id, source, protected_url, label, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(camera_id) DO UPDATE SET
                        source = excluded.source,
                        protected_url = excluded.protected_url,
                        label = excluded.label,
                        updated_at = excluded.updated_at""",
                    (camera_id, source, protected_url, label.strip()[:80], now_iso),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()

    def get_camera_config(self, camera_id: str) -> dict | None:
        conn = self.open_db()
        try:
            row = conn.execute(
                "SELECT camera_id, source, protected_url, label, updated_at FROM camera_config WHERE camera_id = ?",
                (camera_id,),
            ).fetchone()
            return dict(row) if row is not None else None
        finally:
            conn.close()

    def save_event_once(
        self,
        event_id: str,
        episode_id: str,
        camera_id: str,
        payload: dict,
        is_test: bool = False,
        target_device_id: str | None = None,
        ttl_seconds: int = 60,
        now_dt: datetime | None = None,
    ) -> tuple[dict, bool]:
        now = now_dt or utc_now()
        now_iso = utc_now_iso(now)
        expires_iso = utc_now_iso(now + timedelta(seconds=ttl_seconds))
        payload_json = json.dumps(payload, ensure_ascii=False)

        with self._write_lock:
            conn = self.open_db()
            try:
                conn.execute("BEGIN IMMEDIATE")
                existing = conn.execute(
                    "SELECT cursor, event_id, episode_id, camera_id, is_test, payload_json, created_at, ack_at "
                    "FROM events WHERE episode_id = ?",
                    (episode_id,),
                ).fetchone()
                if existing is not None:
                    conn.execute("COMMIT")
                    return self._format_event_row(existing), False

                cur = conn.execute(
                    """INSERT INTO events (event_id, episode_id, camera_id, is_test, payload_json, created_at, ack_at)
                    VALUES (?, ?, ?, ?, ?, ?, NULL)""",
                    (event_id, episode_id, camera_id, 1 if is_test else 0, payload_json, now_iso),
                )
                cursor_val = int(cur.lastrowid)

                if target_device_id is not None:
                    devices = conn.execute(
                        "SELECT device_id FROM devices WHERE device_id = ? AND active = 1 AND push_value IS NOT NULL AND push_value != ''",
                        (target_device_id,),
                    ).fetchall()
                else:
                    devices = conn.execute(
                        "SELECT device_id FROM devices WHERE active = 1 AND push_value IS NOT NULL AND push_value != ''"
                    ).fetchall()

                for dev in devices:
                    conn.execute(
                        """INSERT OR IGNORE INTO outbox
                        (event_id, device_id, state, attempts, next_attempt_at, expires_at, last_error, provider_message_id, created_at, updated_at)
                        VALUES (?, ?, 'pending', 0, ?, ?, NULL, NULL, ?, ?)""",
                        (event_id, dev["device_id"], now_iso, expires_iso, now_iso, now_iso),
                    )

                cutoff_iso = utc_now_iso(now - timedelta(days=self.event_retention_days))
                conn.execute(
                    """DELETE FROM events
                    WHERE created_at < ?
                       OR cursor NOT IN (
                           SELECT cursor FROM events ORDER BY cursor DESC LIMIT ?
                       )""",
                    (cutoff_iso, self.max_events_retained),
                )

                conn.execute("COMMIT")
                record = {
                    "cursor": cursor_val,
                    "event_id": event_id,
                    "episode_id": episode_id,
                    "camera_id": camera_id,
                    "is_test": is_test,
                    "payload": payload,
                    "created_at": now_iso,
                    "ack_at": None,
                }
                return record, True
            except Exception:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise
            finally:
                conn.close()

    @staticmethod
    def _format_event_row(row: sqlite3.Row) -> dict:
        payload = json.loads(row["payload_json"])
        return {
            "cursor": int(row["cursor"]),
            "event_id": str(row["event_id"]),
            "episode_id": str(row["episode_id"]),
            "camera_id": str(row["camera_id"]),
            "is_test": bool(row["is_test"]),
            "payload": payload,
            "created_at": str(row["created_at"]),
            "ack_at": row["ack_at"],
        }

    def list_events(self, after_cursor: int = 0, limit: int = 50) -> tuple[list[dict], int]:
        safe_limit = max(1, min(int(limit), 100))
        conn = self.open_db()
        try:
            rows = conn.execute(
                """SELECT cursor, event_id, episode_id, camera_id, is_test, payload_json, created_at, ack_at
                FROM events
                WHERE cursor > ?
                ORDER BY cursor ASC
                LIMIT ?""",
                (int(after_cursor), safe_limit),
            ).fetchall()
            items = [self._format_event_row(r) for r in rows]
            next_cursor = items[-1]["cursor"] if items else int(after_cursor)
            return items, next_cursor
        finally:
            conn.close()

    def get_event(self, event_id: str) -> dict | None:
        conn = self.open_db()
        try:
            row = conn.execute(
                """SELECT cursor, event_id, episode_id, camera_id, is_test, payload_json, created_at, ack_at
                FROM events WHERE event_id = ?""",
                (event_id,),
            ).fetchone()
            return self._format_event_row(row) if row is not None else None
        finally:
            conn.close()

    def ack_event(self, event_id: str, now_dt: datetime | None = None) -> dict | None:
        now_iso = utc_now_iso(now_dt)
        with self._write_lock:
            conn = self.open_db()
            try:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    """SELECT cursor, event_id, episode_id, camera_id, is_test, payload_json, created_at, ack_at
                    FROM events WHERE event_id = ?""",
                    (event_id,),
                ).fetchone()
                if row is None:
                    conn.execute("COMMIT")
                    return None
                if row["ack_at"] is None:
                    conn.execute(
                        "UPDATE events SET ack_at = ? WHERE event_id = ?",
                        (now_iso, event_id),
                    )
                    row = conn.execute(
                        """SELECT cursor, event_id, episode_id, camera_id, is_test, payload_json, created_at, ack_at
                        FROM events WHERE event_id = ?""",
                        (event_id,),
                    ).fetchone()
                conn.execute("COMMIT")
                assert row is not None
                return self._format_event_row(row)
            except Exception:
                conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()

    def expire_stale_outbox(self, now_dt: datetime | None = None) -> int:
        now_iso = utc_now_iso(now_dt)
        with self._write_lock:
            conn = self.open_db()
            try:
                conn.execute("BEGIN IMMEDIATE")
                cur = conn.execute(
                    """UPDATE outbox
                    SET state = 'expired', last_error = COALESCE(last_error, 'ttl_expired'), updated_at = ?
                    WHERE state = 'pending' AND expires_at <= ?""",
                    (now_iso, now_iso),
                )
                conn.execute("COMMIT")
                return int(cur.rowcount)
            except Exception:
                conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()

    def fetch_due_outbox(self, now_dt: datetime | None = None, limit: int = 20) -> list[dict]:
        now = now_dt or utc_now()
        now_iso = utc_now_iso(now)
        self.expire_stale_outbox(now_dt=now)
        conn = self.open_db()
        try:
            rows = conn.execute(
                """SELECT
                    o.id, o.event_id, o.device_id, o.state, o.attempts,
                    o.next_attempt_at, o.expires_at, o.last_error, o.provider_message_id,
                    e.payload_json,
                    d.active AS device_active, d.push_kind, d.push_value, d.sound_enabled
                FROM outbox o
                JOIN events e ON e.event_id = o.event_id
                JOIN devices d ON d.device_id = o.device_id
                WHERE o.state = 'pending' AND o.next_attempt_at <= ?
                ORDER BY o.id ASC
                LIMIT ?""",
                (now_iso, int(limit)),
            ).fetchall()
            results = []
            for r in rows:
                item = dict(r)
                item["payload"] = json.loads(item.pop("payload_json"))
                results.append(item)
            return results
        finally:
            conn.close()

    def list_outbox(self, event_id: str | None = None) -> list[dict]:
        conn = self.open_db()
        try:
            if event_id:
                rows = conn.execute("SELECT * FROM outbox WHERE event_id = ? ORDER BY id ASC", (event_id,)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM outbox ORDER BY id ASC").fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def mark_outbox_accepted(
        self, outbox_id: int, message_id: str | None, attempts: int, now_dt: datetime | None = None
    ) -> None:
        now_iso = utc_now_iso(now_dt)
        with self._write_lock:
            conn = self.open_db()
            try:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(
                    """UPDATE outbox
                    SET state = 'accepted', attempts = ?, provider_message_id = ?, last_error = NULL, updated_at = ?
                    WHERE id = ?""",
                    (attempts, message_id, now_iso, outbox_id),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()

    def mark_outbox_retry(
        self,
        outbox_id: int,
        attempts: int,
        next_attempt_at: str,
        last_error: str | None,
        now_dt: datetime | None = None,
    ) -> None:
        now_iso = utc_now_iso(now_dt)
        with self._write_lock:
            conn = self.open_db()
            try:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(
                    """UPDATE outbox
                    SET state = 'pending', attempts = ?, next_attempt_at = ?, last_error = ?, updated_at = ?
                    WHERE id = ? AND state = 'pending'""",
                    (attempts, next_attempt_at, last_error, now_iso, outbox_id),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()

    def mark_outbox_terminal(
        self,
        outbox_id: int,
        state: str,
        attempts: int,
        last_error: str | None,
        now_dt: datetime | None = None,
    ) -> None:
        assert state in ("failed", "expired")
        now_iso = utc_now_iso(now_dt)
        with self._write_lock:
            conn = self.open_db()
            try:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(
                    """UPDATE outbox
                    SET state = ?, attempts = ?, last_error = ?, updated_at = ?
                    WHERE id = ?""",
                    (state, attempts, last_error, now_iso, outbox_id),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()

    def get_last_outbox_state(self) -> str | None:
        conn = self.open_db()
        try:
            row = conn.execute("SELECT state FROM outbox ORDER BY updated_at DESC, id DESC LIMIT 1").fetchone()
            return str(row["state"]) if row is not None else None
        finally:
            conn.close()
