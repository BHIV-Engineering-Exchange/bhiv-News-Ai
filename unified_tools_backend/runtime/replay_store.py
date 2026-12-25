from contextlib import closing
import copy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from threading import Lock


class ReplayStore:
    """
    Thread-safe, restart-durable replay store for Samachar.

    Uses WAL SQLite at `<OUTPUT_STORAGE_ROOT>/replay_store.db` (or
    `SAMACHAR_REPLAY_DB_PATH`) by default, and supports atomic JSON-file
    persistence when `REPLAY_STORE_PATH` is explicitly configured.
    """

    _records = {}
    _loaded_path = None
    _lock = Lock()
    _default_path = Path(__file__).resolve().parent.parent / "replay_store.json"

    @staticmethod
    def _encode_scope(scope: tuple[str, ...]) -> str:
        return json.dumps(list(scope), ensure_ascii=False, separators=(",", ":"))

    @staticmethod
    def _make_key(input_fingerprint: str, scope: tuple[str, ...] = ()) -> str:
        if not scope:
            return input_fingerprint
        encoded_scope = ReplayStore._encode_scope(scope)
        return f"scoped::{encoded_scope}::{input_fingerprint}"

    @classmethod
    def _uses_json_store(cls) -> bool:
        return bool((os.getenv("REPLAY_STORE_PATH") or "").strip())

    @classmethod
    def _get_store_path(cls) -> Path:
        configured = (os.getenv("REPLAY_STORE_PATH") or "").strip()
        if configured:
            return Path(configured).expanduser().resolve()
        return cls._default_path

    @classmethod
    def _ensure_loaded_locked(cls) -> None:
        store_path = cls._get_store_path()
        if cls._loaded_path == store_path:
            return

        cls._records = {}
        if store_path.is_file():
            try:
                raw = json.loads(store_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    cls._records = {
                        k: v
                        for k, v in raw.items()
                        if isinstance(k, str) and isinstance(v, dict)
                    }
            except (OSError, json.JSONDecodeError):
                cls._records = {}

        cls._loaded_path = store_path

    @classmethod
    def _persist_locked(cls) -> None:
        store_path = cls._get_store_path()
        store_path.parent.mkdir(parents=True, exist_ok=True)
        temp_name = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=store_path.parent,
                prefix=f".{store_path.name}.",
                suffix=".tmp",
                delete=False,
            ) as temporary:
                temp_name = temporary.name
                json.dump(
                    cls._records,
                    temporary,
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
                temporary.flush()
                os.fsync(temporary.fileno())
            os.replace(temp_name, store_path)
        except Exception:
            if temp_name:
                try:
                    os.unlink(temp_name)
                except OSError:
                    pass
            raise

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

        with cls._lock:
            if cls._uses_json_store():
                cls._ensure_loaded_locked()
                record = cls._records.get(cls._make_key(input_fingerprint, scope))
                return copy.deepcopy(record) if record is not None else None

            scope_key = cls._encode_scope(scope)
            with closing(cls._connect()) as conn:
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

        created_at = datetime.now(timezone.utc).isoformat()
        result_snapshot = copy.deepcopy(result)

        with cls._lock:
            if cls._uses_json_store():
                cls._ensure_loaded_locked()
                key = cls._make_key(input_fingerprint, scope)
                existing_record = cls._records.get(key)
                if existing_record is not None:
                    return copy.deepcopy(existing_record)

                record = {
                    "input_fingerprint": input_fingerprint,
                    "trace_id": trace_id,
                    "input_type": input_type,
                    "schema_version": schema_version,
                    "created_at": created_at,
                    "result": result_snapshot,
                }
                cls._records[key] = record
                cls._persist_locked()
                return copy.deepcopy(record)

            scope_key = cls._encode_scope(scope)
            result_json = json.dumps(result_snapshot, ensure_ascii=False, separators=(",", ":"))
            with closing(cls._connect()) as conn:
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
            if cls._uses_json_store():
                cls._ensure_loaded_locked()
                return len(cls._records)

            with closing(cls._connect()) as conn:
                row = conn.execute("SELECT COUNT(*) FROM replay_records").fetchone()
                return int(row[0]) if row else 0

    @classmethod
    def clear(cls):
        """Clear runtime and persisted replay records. Intended for tests only."""
        with cls._lock:
            if cls._uses_json_store():
                store_path = cls._get_store_path()
                cls._records.clear()
                cls._loaded_path = store_path
                if store_path.exists():
                    try:
                        store_path.unlink()
                    except OSError:
                        pass
                return

            with closing(cls._connect()) as conn:
                conn.execute("DELETE FROM replay_records")
                conn.commit()
