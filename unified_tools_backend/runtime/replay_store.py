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

    Maps deterministic input fingerprints to their
    original canonical intelligence result and persists
    records across process restarts.
    """

    _records = {}
    _loaded_path = None
    _lock = Lock()
    _default_path = Path(__file__).resolve().parent.parent / "replay_store.json"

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
        input_fingerprint: str
    ):
        """
        Return the previously stored canonical result
        for an input fingerprint.
        """

        if not input_fingerprint:
            return None

        with cls._lock:
            cls._ensure_loaded_locked()
            record = cls._records.get(
                input_fingerprint
            )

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

            existing_record = cls._records.get(
                input_fingerprint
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

            cls._records[
                input_fingerprint
            ] = record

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
