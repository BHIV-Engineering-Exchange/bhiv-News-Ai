"""Samachar (public) vs. Guptachar (sensitive/strategic) governance boundary."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from threading import Lock
from typing import Any, Dict, List, Optional
import uuid

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from intelligence_query.query_engine import (  # noqa: E402
    _route_for_result,
    build_response,
    filter_events,
    join_events_signals,
)
from runtime.output_store import OutputStore  # noqa: E402
from truth_intelligence.pipeline_integration import TruthIntelligenceLayer  # noqa: E402


def get_guptachar_storage_root() -> str:
    configured = (os.getenv("GUPTACHAR_STORAGE_ROOT") or "").strip()
    if configured:
        return configured
    default_dir = Path(__file__).resolve().parent.parent / "output_guptachar"
    return str(default_dir)


def get_guptachar_ledger_path() -> Path:
    configured = (os.getenv("GUPTACHAR_LEDGER_PATH") or "").strip()
    if configured:
        return Path(configured).expanduser().resolve()
    return Path(get_guptachar_storage_root()).expanduser().resolve() / "guptachar_records.json"


class GuptacharGovernanceService:
    """
    Isolated sensitive/strategic intelligence ingestion, truth enrichment,
    and query routing for Guptachar, strictly separated from public Samachar stores.
    """

    SCHEMA_VERSION = "1.0.0"
    _ledger_lock = Lock()

    def __init__(self, *, storage_root: Optional[str] = None):
        self.storage_root = storage_root or get_guptachar_storage_root()
        self.output_store = OutputStore(self.storage_root)
        self.ledger_path = Path(self.storage_root).expanduser().resolve() / "guptachar_records.json"
        self.truth_layer = TruthIntelligenceLayer()

    def _load_ledger_locked(self) -> List[Dict[str, Any]]:
        if not self.ledger_path.is_file():
            return []
        try:
            payload = json.loads(self.ledger_path.read_text(encoding="utf-8"))
            if isinstance(payload, list):
                return [row for row in payload if isinstance(row, dict)]
        except (OSError, json.JSONDecodeError):
            pass
        return []

    def _save_ledger_locked(self, rows: List[Dict[str, Any]]) -> None:
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        temp_name = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.ledger_path.parent,
                prefix=f".{self.ledger_path.name}.",
                suffix=".tmp",
                delete=False,
            ) as tmp:
                temp_name = tmp.name
                json.dump(rows, tmp, ensure_ascii=False, separators=(",", ":"))
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(temp_name, self.ledger_path)
        except Exception:
            if temp_name and os.path.exists(temp_name):
                try:
                    os.unlink(temp_name)
                except OSError:
                    pass
            raise

    def ingest_sensitive(
        self,
        *,
        summary: str,
        geo: str,
        signal_type: str = "high",
        timestamp: Optional[str] = None,
        sources: Optional[List[Dict[str, Any]]] = None,
        truth_level: Optional[int] = None,
        conflict_flag: bool = False,
        is_sensitive: bool = True,
        event_id: Optional[str] = None,
        actor_user: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        clean_summary = str(summary or "").strip()
        clean_geo = str(geo or "").strip()
        if not clean_summary:
            raise ValueError("Sensitive intelligence summary cannot be empty")
        if not clean_geo:
            raise ValueError("geo is required")

        ts = timestamp or datetime.now(timezone.utc).isoformat()
        clean_event_id = (event_id or "").strip() or f"GUP-EVT-{uuid.uuid4().hex[:10]}"
        trace_id = f"GUP-{uuid.uuid4().hex[:12]}"
        execution_id = f"EXEC-GUP-{uuid.uuid4().hex[:12].upper()}"

        event_payload = {
            "event_id": clean_event_id,
            "summary": clean_summary,
            "geo": clean_geo,
            "timestamp": ts,
            "sources": sources or [],
        }
        truth_signals = self.truth_layer.get_truth_signals(event_payload, [event_payload])

        resolved_truth = truth_level if truth_level is not None else int(
            truth_signals.get("truth_classification", {}).get("truth_level", 1)
        )
        # Guptachar ingestion forces sensitive containment regardless of truth_level.
        enforced_sensitive = bool(is_sensitive or resolved_truth <= 1 or True)
        conflict_info = truth_signals.get("conflict_detection") or {}
        resolved_conflict = bool(
            conflict_flag
            or conflict_info.get("has_conflict", False)
            or conflict_info.get("conflict_detected", False)
        )

        record_for_routing = {
            "event_id": clean_event_id,
            "geo": clean_geo,
            "timestamp": ts,
            "truth_level": resolved_truth,
            "conflict_flag": resolved_conflict,
            "signal_type": signal_type.strip().lower() or "high",
            "is_sensitive": enforced_sensitive,
            "summary": clean_summary,
        }
        assigned_route = _route_for_result(record_for_routing)
        fingerprint_raw = json.dumps(record_for_routing, sort_keys=True, separators=(",", ":"))
        input_fingerprint = "sha256:" + hashlib.sha256(fingerprint_raw.encode("utf-8")).hexdigest()

        canonical = {
            "schema_version": self.SCHEMA_VERSION,
            "trace_id": trace_id,
            "execution_id": execution_id,
            "boundary": "guptachar",
            "route": assigned_route,
            "public_exposure_allowed": False,
            "input_fingerprint": input_fingerprint,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "event": record_for_routing,
            "truth_intelligence": truth_signals,
            "actor": {
                "user_id": (actor_user or {}).get("user_id"),
                "roles": (actor_user or {}).get("roles", []),
                "tenant_id": (actor_user or {}).get("tenant_id"),
            },
        }
        manifest = self.output_store.write_result(
            canonical,
            execution_id=execution_id,
            input_fingerprint=input_fingerprint,
        )
        canonical["output_manifest"] = manifest

        with self._ledger_lock:
            rows = self._load_ledger_locked()
            rows.append({**record_for_routing, "trace_id": trace_id, "boundary": "guptachar",
                         "tenant_id": canonical["actor"]["tenant_id"]})
            self._save_ledger_locked(rows)

        return canonical

    def get_record(self, trace_id: str, *, tenant_id: Optional[str]) -> tuple[Dict[str, Any], Dict[str, Any]]:
        result, manifest = self.output_store.read_by_trace_id(trace_id)
        if (result.get("boundary") != "guptachar" or not tenant_id
                or (result.get("actor") or {}).get("tenant_id") != tenant_id):
            raise PermissionError("Guptachar access denied")
        return result, manifest

    def query(
        self,
        query_params: Dict[str, Any],
        *,
        public_only: bool,
        include_registry_dir: Optional[str] = None,
        registry: str = "demo",
        tenant_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Query Samachar/Guptachar intelligence strictly enforcing public_only on public paths.
        When public_only=True, Guptachar's isolated ledger is NEVER read.
        """
        records: List[Dict[str, Any]] = []

        if not public_only:
            with self._ledger_lock:
                records.extend(row for row in self._load_ledger_locked()
                               if tenant_id and row.get("tenant_id") == tenant_id)

        registry_dir = include_registry_dir or str(PROJECT_ROOT / "intelligence_query" / "data")
        events_path = Path(registry_dir) / f"{registry}_intel_events.json"
        signals_path = Path(registry_dir) / f"{registry}_signals.json"
        if not events_path.is_file() and (Path(registry_dir) / "data").is_dir():
            events_path = Path(registry_dir) / "data" / f"{registry}_intel_events.json"
            signals_path = Path(registry_dir) / "data" / f"{registry}_signals.json"
        if events_path.is_file() and signals_path.is_file():
            events = json.loads(events_path.read_text(encoding="utf-8"))
            signals = json.loads(signals_path.read_text(encoding="utf-8"))
            if isinstance(events, dict):
                events = events.get("events", [])
            if isinstance(signals, dict):
                signals = signals.get("signals", [])
            if not public_only:
                events = [event for event in events if tenant_id and event.get("tenant_id") == tenant_id]
                signals = [signal for signal in signals if tenant_id and signal.get("tenant_id") == tenant_id]
            records.extend(join_events_signals(events=events, signals=signals))

        filtered = filter_events(
            events=records,
            geo=query_params.get("geo"),
            start_time=query_params.get("start_time"),
            end_time=query_params.get("end_time"),
            min_truth_level=query_params.get("min_truth_level"),
            signal_type=query_params.get("signal_type"),
            conflict_flag=query_params.get("conflict_flag"),
        )
        return build_response(query=query_params, filtered_results=filtered, public_only=public_only)
