import copy
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock


class ReplayStore:
    """
    Thread-safe, restart-durable SQLite-backed replay store for Samachar.

    Maps deterministic input fingerprints within an optional scope
    to their original canonical intelligence result.

    Preserves the original `get`, `save`, `count`, `clear` interface
    while persisting records to `<OUTPUT_STORAGE_ROOT>/replay_store.db`
    (or `SAMACHAR_REPLAY_DB_PATH` if explicitly set) using WAL mode.
    """

    _lock = Lock()

    @classmethod
    def _db_path(cls) -> Path:
        explicit = os.getenv("SAMACHAR_REPLAY_DB_PATH", "").strip()
        if explicit:
            path = Path(explicit).expanduser().resolve()
        else:
            root = Path(os.getenv("OUTPUT_STORAGE_ROOT", "output")).expanduser().resolve()
            path = root / "replay_store.db"
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    @classmethod
    def _connect(cls) -> sqlite3.Connection:
        conn = sqlite3.connect(str(cls._db_path()), timeout=10.0)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS replay_records (
                scope_key TEXT NOT NULL,
                input_fingerprint TEXT NOT NULL,
                trace_id TEXT NOT NULL,
                input_type TEXT NOT NULL,
                schema_version TEXT NOT NULL,
                created_at TEXT NOT NULL,
                result_json TEXT NOT NULL,
                PRIMARY KEY (scope_key, input_fingerprint)
            )
            """
        )
        conn.commit()
        return conn

    @staticmethod
    def _encode_scope(scope: tuple[str, ...]) -> str:
        return json.dumps(list(scope), ensure_ascii=False, separators=(",", ":"))

    @classmethod
    def get(
        cls,
        input_fingerprint: str,
        *,
        scope: tuple[str, ...] = (),
    ):
        """Return the previously stored canonical result for an input fingerprint."""
        if not input_fingerprint:
            return None

        scope_key = cls._encode_scope(scope)
        with cls._lock:
            with cls._connect() as conn:
                row = conn.execute(
                    """
                    SELECT input_fingerprint, trace_id, input_type, schema_version, created_at, result_json
                    FROM replay_records
                    WHERE scope_key = ? AND input_fingerprint = ?
                    """,
                    (scope_key, input_fingerprint),
                ).fetchone()

        if row is None:
            return None

        return {
            "input_fingerprint": row[0],
            "trace_id": row[1],
            "input_type": row[2],
            "schema_version": row[3],
            "created_at": row[4],
            "result": copy.deepcopy(json.loads(row[5])),
        }

    @classmethod
    def save(
        cls,
        input_fingerprint: str,
        trace_id: str,
        input_type: str,
        schema_version: str,
        result: dict,
        *,
        scope: tuple[str, ...] = (),
    ) -> dict:
        """Save the original canonical result without overwriting existing records."""
        if not input_fingerprint:
            raise ValueError("Replay input fingerprint is required")
        if not trace_id:
            raise ValueError("Replay trace_id is required")
        if not isinstance(result, dict):
            raise ValueError("Replay result must be a dictionary")

        scope_key = cls._encode_scope(scope)
        created_at = datetime.now(timezone.utc).isoformat()
        result_snapshot = copy.deepcopy(result)
        result_json = json.dumps(result_snapshot, ensure_ascii=False, separators=(",", ":"))

        with cls._lock:
            with cls._connect() as conn:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO replay_records (
                        scope_key, input_fingerprint, trace_id, input_type, schema_version, created_at, result_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (scope_key, input_fingerprint, trace_id, input_type, schema_version, created_at, result_json),
                )
                conn.commit()
                row = conn.execute(
                    """
                    SELECT input_fingerprint, trace_id, input_type, schema_version, created_at, result_json
                    FROM replay_records
                    WHERE scope_key = ? AND input_fingerprint = ?
                    """,
                    (scope_key, input_fingerprint),
                ).fetchone()

        return {
            "input_fingerprint": row[0],
            "trace_id": row[1],
            "input_type": row[2],
            "schema_version": row[3],
            "created_at": row[4],
            "result": copy.deepcopy(json.loads(row[5])),
        }

    @classmethod
    def count(cls) -> int:
        """Return the number of replay records."""
        with cls._lock:
            with cls._connect() as conn:
                row = conn.execute("SELECT COUNT(*) FROM replay_records").fetchone()
                return int(row[0]) if row else 0

    @classmethod
    def clear(cls):
        """Clear runtime replay records. Intended for tests only."""
        with cls._lock:
            with cls._connect() as conn:
                conn.execute("DELETE FROM replay_records")
                conn.commit()
