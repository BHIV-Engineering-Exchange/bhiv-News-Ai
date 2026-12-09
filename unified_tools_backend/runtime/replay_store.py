import copy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
from threading import Lock


class ReplayStore:
    """
    Thread-safe JSON-file-backed replay store for Samachar.

    Maps deterministic input fingerprints within an optional scope
    to their original canonical intelligence result and persists
    records across process restarts.
    """

    _records = {}
    _loaded_path = None
    _lock = Lock()
    _default_path = Path(__file__).resolve().parent.parent / "replay_store.json"

    @staticmethod
    def _make_key(
        input_fingerprint: str,
        scope: tuple[str, ...] = (),
    ) -> str:
        if not scope:
            return input_fingerprint
        normalized_scope = [str(part) for part in scope]
        encoded_scope = json.dumps(
            normalized_scope,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        return f"scoped::{encoded_scope}::{input_fingerprint}"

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
    def get(
        cls,
        input_fingerprint: str,
        *,
        scope: tuple[str, ...] = (),
    ):
        """
        Return the previously stored canonical result
        for an input fingerprint.
        """

        if not input_fingerprint:
            return None

        with cls._lock:
            cls._ensure_loaded_locked()
            key = cls._make_key(input_fingerprint, scope)
            record = cls._records.get(key)

            if record is None:
                return None

            return copy.deepcopy(record)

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
        """
        Save the original canonical result.

        Existing fingerprint records are never
        overwritten.
        """

        if not input_fingerprint:
            raise ValueError(
                "Replay input fingerprint is required"
            )

        if not trace_id:
            raise ValueError(
                "Replay trace_id is required"
            )

        if not isinstance(result, dict):
            raise ValueError(
                "Replay result must be a dictionary"
            )

        with cls._lock:
            cls._ensure_loaded_locked()
            key = cls._make_key(input_fingerprint, scope)
            existing_record = cls._records.get(
                key
            )

            if existing_record is not None:
                return copy.deepcopy(
                    existing_record
                )

            record = {
                "input_fingerprint": (
                    input_fingerprint
                ),
                "trace_id": trace_id,
                "input_type": input_type,
                "schema_version": schema_version,
                "created_at": (
                    datetime.now(
                        timezone.utc
                    ).isoformat()
                ),
                "result": copy.deepcopy(result),
            }

            cls._records[key] = record

            cls._persist_locked()

            return copy.deepcopy(record)

    @classmethod
    def count(cls) -> int:
        """
        Return the number of replay records.
        """

        with cls._lock:
            cls._ensure_loaded_locked()
            return len(cls._records)

    @classmethod
    def clear(cls):
        """
        Clear runtime and persisted replay records.

        Intended for tests only.
        """

        with cls._lock:
            store_path = cls._get_store_path()
            cls._records.clear()
            cls._loaded_path = store_path
            if store_path.exists():
                try:
                    store_path.unlink()
                except OSError:
                    pass
