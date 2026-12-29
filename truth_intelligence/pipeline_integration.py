"""
Pipeline Integration Module - Phase 6 of Truth Intelligence Layer.
Integrates truth intelligence components into the event extraction pipeline.
"""

from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .truth_classifier import TruthLevel, classify_truth_level, get_event_truth_metadata
from .source_reliability import (
    SourceReliabilityScorer,
    _get_reliability_tier,
    get_source_reliability_score,
    get_source_metadata,
    update_source_verification
)
from .event_matcher import EventMatcher, match_events, get_matched_event_groups
from .conflict_detector import ConflictDetector, detect_conflicts, get_event_conflict_metadata
from .truth_state_engine import TruthStateEngine, resolve_truth_state


_BLOCKED_PREFIXES = ("GUP-",)
_RESTRICTED_ROUTES = {"guptachar"}
_RESTRICTED_SENSITIVITY_LEVELS = {"restricted", "secret", "confidential", "classified", "internal"}
_ALLOWED_PUBLIC_ROUTES = {"", "samachar"}
_ALLOWED_PUBLIC_SENSITIVITY = {"", "public"}
_PUBLIC_GROUP_KEYS = ("group_id", "event_count", "match_score", "match_reasons")
_PUBLIC_SOURCE_KEYS = (
    "source_id",
    "reliability_score",
    "citation_count",
    "is_reliable",
    "reliability_tier",
    "total_reports",
    "verified_reports",
    "false_reports",
)


def _normalize_bool(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes"}:
            return True
        if lowered in {"false", "0", "no"}:
            return False
    return None


def _to_int(value: Any) -> Optional[int]:
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _has_blocked_prefix(record: Dict[str, Any]) -> bool:
    for key in ("trace_id", "event_id", "source_trace_id"):
        val = record.get(key)
        if isinstance(val, str) and val.strip().upper().startswith(_BLOCKED_PREFIXES):
            return True
    return False


def is_restricted_event_for_public(
    record: Any,
    *,
    require_explicit_public: bool = True,
) -> bool:
    """
    Fail-closed public/restricted boundary check for truth_intelligence.

    Mirrors runtime.guptachar_boundary.classify_intelligence_record rules so
    restricted, sensitive, GUP-prefixed, malformed, or ambiguously classified
    records can never enter public truth intelligence outputs.
    """
    if not isinstance(record, dict):
        return True

    if _has_blocked_prefix(record):
        return True

    if str(record.get("boundary") or "").strip().lower() in _RESTRICTED_ROUTES:
        return True

    if "classification" in record and not isinstance(record.get("classification"), dict):
        return True

    nested = record.get("classification")
    meta = nested if isinstance(nested, dict) else record

    outer_route = str(record.get("route") or "").strip().lower()
    outer_sensitivity = str(record.get("sensitivity_level") or "").strip().lower()
    outer_sensitive = _normalize_bool(record.get("is_sensitive"))
    if (
        outer_route in _RESTRICTED_ROUTES
        or outer_sensitivity in _RESTRICTED_SENSITIVITY_LEVELS
        or outer_sensitive is True
        or ("is_sensitive" in record and outer_sensitive is None)
    ):
        return True

    explicit_route = str(meta.get("route") or "").strip().lower()
    sensitivity_level = str(meta.get("sensitivity_level") or "").strip().lower()
    is_sensitive = _normalize_bool(meta.get("is_sensitive"))
    truth_level = _to_int(meta.get("truth_level"))

    if (
        explicit_route in _RESTRICTED_ROUTES
        or str(meta.get("boundary") or "").strip().lower() in _RESTRICTED_ROUTES
        or sensitivity_level in _RESTRICTED_SENSITIVITY_LEVELS
        or is_sensitive is True
        or ("is_sensitive" in meta and is_sensitive is None)
        or explicit_route not in _ALLOWED_PUBLIC_ROUTES
        or sensitivity_level not in _ALLOWED_PUBLIC_SENSITIVITY
        or outer_route not in _ALLOWED_PUBLIC_ROUTES
        or outer_sensitivity not in _ALLOWED_PUBLIC_SENSITIVITY
        or ("truth_level" in meta and truth_level is None)
    ):
        return True

    if not require_explicit_public:
        return False

    explicit_public = (
        explicit_route == "samachar"
        and sensitivity_level == "public"
        and is_sensitive is False
        and "truth_level" not in meta
    )
    if not explicit_public and (is_sensitive is None or truth_level not in (2, 3, 4)):
        return True

    return False


def filter_public_events(events: Any) -> List[Dict[str, Any]]:
    """Return only fail-closed verified public events from a candidate list."""
    if not isinstance(events, list):
        return []
    return [e for e in events if not is_restricted_event_for_public(e, require_explicit_public=True)]


def filter_public_sources(sources: Any) -> List[Dict[str, Any]]:
    """Drop restricted/sensitive/malformed source entries in public mode."""
    if not isinstance(sources, list):
        return []
    safe_sources: List[Dict[str, Any]] = []
    for source in sources:
        if not isinstance(source, dict):
            continue
        if is_restricted_event_for_public(source, require_explicit_public=False):
            continue
        if str(source.get("source_id") or "").strip().upper().startswith(_BLOCKED_PREFIXES):
            continue
        safe_sources.append(source)
    return safe_sources


def _project_groups(groups: Any) -> List[Dict[str, Any]]:
    """Project matched groups to safe public metadata (no raw content/internal fields)."""
    if not isinstance(groups, list):
        return []
    projected: List[Dict[str, Any]] = []
    for group in groups:
        if not isinstance(group, dict):
            continue
        event_count = group.get("event_count", 0)
        if isinstance(event_count, bool) or not isinstance(event_count, int) or event_count < 0:
            event_count = 0
        raw_score = group.get("match_score", 0.0)
        if isinstance(raw_score, bool) or not isinstance(raw_score, (int, float)) or raw_score != raw_score:
            match_score = 0.0
        else:
            match_score = round(max(0.0, min(1.0, float(raw_score))), 3)
        raw_reasons = group.get("match_reasons", [])
        reasons = [str(r) for r in raw_reasons if isinstance(r, str)] if isinstance(raw_reasons, list) else []
        projected.append({
            "group_id": str(group.get("group_id") or ""),
            "event_count": event_count,
            "match_score": match_score,
            "match_reasons": reasons,
        })
    return projected


def format_source_reliability_output(
    source_reliability_map: Any,
    *,
    default_source_id: str = "unknown",
) -> Dict[str, Any]:
    """Normalize source reliability output to the canonical public schema."""
    clean_map: Dict[str, Dict[str, Any]] = {}
    if isinstance(source_reliability_map, dict):
        # Support already-formatted envelope
        candidate_map = (
            source_reliability_map.get("sources")
            if isinstance(source_reliability_map.get("sources"), dict)
            else source_reliability_map
        )
        for sid, meta in candidate_map.items():
            if not isinstance(sid, str) or not isinstance(meta, dict):
                continue
            if sid.strip().upper().startswith(_BLOCKED_PREFIXES):
                continue
            raw_score = meta.get("reliability_score", 0.0)
            if isinstance(raw_score, bool) or not isinstance(raw_score, (int, float)) or raw_score != raw_score:
                score = 0.0
            else:
                score = round(max(0.0, min(1.0, float(raw_score))), 3)
            citations = meta.get("citation_count", 0)
            if isinstance(citations, bool) or not isinstance(citations, int) or citations < 0:
                citations = 0
            total_reports = meta.get("total_reports", 0)
            verified_reports = meta.get("verified_reports", 0)
            false_reports = meta.get("false_reports", 0)
            clean_map[sid] = {
                "source_id": str(meta.get("source_id") or sid),
                "reliability_score": score,
                "citation_count": citations,
                "is_reliable": bool(score >= 0.70),
                "reliability_tier": _get_reliability_tier(score),
                "total_reports": total_reports if isinstance(total_reports, int) and not isinstance(total_reports, bool) else 0,
                "verified_reports": verified_reports if isinstance(verified_reports, int) and not isinstance(verified_reports, bool) else 0,
                "false_reports": false_reports if isinstance(false_reports, int) and not isinstance(false_reports, bool) else 0,
            }

    if clean_map:
        primary_sid, primary_meta = next(iter(clean_map.items()))
        avg_score = round(sum(m["reliability_score"] for m in clean_map.values()) / len(clean_map), 3)
        return {
            "source_id": primary_meta["source_id"] or primary_sid,
            "reliability_score": primary_meta["reliability_score"],
            "average_reliability_score": avg_score,
            "reliability_tier": primary_meta["reliability_tier"],
            "is_reliable": primary_meta["is_reliable"],
            "citation_count": primary_meta["citation_count"],
            "sources": clean_map,
        }

    return {
        "source_id": str(default_source_id or "unknown"),
        "reliability_score": 0.0,
        "average_reliability_score": 0.0,
        "reliability_tier": _get_reliability_tier(0.0),
        "is_reliable": False,
        "citation_count": 0,
        "sources": {},
    }


def format_event_match_output(event_matching: Any) -> Dict[str, Any]:
    """Normalize event matching output to the canonical safe public schema."""
    if not isinstance(event_matching, dict):
        return {
            "is_matched": False,
            "matched_group_count": 0,
            "matched_event_count": 0,
            "groups": [],
        }
    raw_groups = event_matching.get("groups")
    if raw_groups is None:
        raw_groups = event_matching.get("matched_groups", [])
    groups = _project_groups(raw_groups)
    matched_event_count = sum(g["event_count"] for g in groups)
    is_matched = len(groups) > 0
    return {
        "is_matched": is_matched,
        "matched_group_count": len(groups),
        "matched_event_count": matched_event_count,
        "groups": groups,
    }


def format_conflict_flags_output(conflict_detection: Any) -> Dict[str, Any]:
    """Normalize conflict detection output to the canonical public schema."""
    if not isinstance(conflict_detection, dict):
        return {
            "conflict_flag": False,
            "has_conflict": False,
            "conflict_types": [],
            "conflicting_fields": [],
            "conflict_count": 0,
            "conflicting_event_count": 0,
        }
    flag = bool(
        conflict_detection.get("conflict_flag")
        or conflict_detection.get("has_conflict")
        or conflict_detection.get("conflict_detected")
    )
    raw_types = conflict_detection.get("conflict_types", [])
    conflict_types = [str(t) for t in raw_types if isinstance(t, str)] if isinstance(raw_types, list) else []
    raw_fields = conflict_detection.get("conflicting_fields", [])
    conflicting_fields = [str(f) for f in raw_fields if isinstance(f, str)] if isinstance(raw_fields, list) else []
    conflict_count = conflict_detection.get("conflict_count", len(conflict_types))
    if isinstance(conflict_count, bool) or not isinstance(conflict_count, int) or conflict_count < 0:
        conflict_count = len(conflict_types)
    conflicting_event_count = conflict_detection.get("conflicting_event_count", 0)
    if isinstance(conflicting_event_count, bool) or not isinstance(conflicting_event_count, int) or conflicting_event_count < 0:
        conflicting_event_count = 0
    return {
        "conflict_flag": flag,
        "has_conflict": flag,
        "conflict_types": conflict_types,
        "conflicting_fields": conflicting_fields,
        "conflict_count": conflict_count,
        "conflicting_event_count": conflicting_event_count,
    }


def normalize_public_truth_outputs(
    canonical_intelligence: Any,
    *,
    default_source_id: str = "unknown",
) -> Dict[str, Dict[str, Any]]:
    """
    Safely extract and normalize the three required public truth outputs
    (source_reliability, event_match, conflict_flags) from canonical intelligence.
    Handles missing, malformed, or legacy replay payloads without raising.
    """
    record = canonical_intelligence if isinstance(canonical_intelligence, dict) else {}
    truth_signals = record.get("truth_intelligence") if isinstance(record.get("truth_intelligence"), dict) else {}

    raw_sr = record.get("source_reliability")
    if not isinstance(raw_sr, dict):
        raw_sr = truth_signals.get("source_reliability")

    raw_em = record.get("event_match")
    if not isinstance(raw_em, dict):
        raw_em = truth_signals.get("event_matching")

    raw_cf = record.get("conflict_flags")
    if not isinstance(raw_cf, dict):
        raw_cf = truth_signals.get("conflict_detection")

    return {
        "source_reliability": format_source_reliability_output(raw_sr, default_source_id=default_source_id),
        "event_match": format_event_match_output(raw_em),
        "conflict_flags": format_conflict_flags_output(raw_cf),
    }


class _ReadOnlyScoreLookup:
    """Prevents TruthStateEngine from double-incrementing source citation counts."""

    def __init__(self, scores: Dict[str, float]):
        self._scores = scores

    def get_source_reliability_score(self, source: Dict[str, Any], source_id: Optional[str] = None) -> float:
        if not isinstance(source, dict):
            return 0.0
        sid = str(source_id or source.get("source_id") or source.get("source_hash") or "unknown").strip() or "unknown"
        return self._scores.get(sid, 0.0)


@dataclass
class TruthIntelligenceConfig:
    """Configuration for Truth Intelligence Layer."""
    enable_conflict_detection: bool = True
    enable_event_matching: bool = True
    enable_source_scoring: bool = True
    enable_truth_resolution: bool = True
    numeric_tolerance: float = 0.01
    event_matching_window_hours: int = 24
    public_only: bool = False
    isolate_scorer: bool = False


class TruthIntelligenceLayer:
    """
    Main entry point for the Truth Intelligence Layer.

    Integrates all truth intelligence components:
    - Truth Classification
    - Source Reliability Scoring
    - Event Matching
    - Conflict Detection
    - Truth State Resolution
    """

    def __init__(self, config: Optional[TruthIntelligenceConfig] = None):
        """
        Initialize Truth Intelligence Layer.

        Args:
            config: Optional configuration object
        """
        self.config = config or TruthIntelligenceConfig()
        self._use_isolated_scorer = bool(self.config.public_only or self.config.isolate_scorer)
        self._source_scorer = SourceReliabilityScorer()
        self._conflict_detector = ConflictDetector(
            numeric_tolerance=self.config.numeric_tolerance
        )
        self._event_matcher = EventMatcher(
            time_window_hours=self.config.event_matching_window_hours
        )
        self._truth_engine = TruthStateEngine(
            source_scorer=self._source_scorer if self._use_isolated_scorer else None,
            conflict_detector=self._conflict_detector,
        )

    def process_events(
        self,
        events: List[Dict[str, Any]],
        registry_id: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Process events through the full Truth Intelligence pipeline.

        Args:
            events: List of events from Event Extraction Layer (Seeya)
            registry_id: Optional registry reference ID for grouping

        Returns:
            Events enriched with truth intelligence signals
        """
        safe_events = filter_public_events(events) if self.config.public_only else (
            [e for e in events if isinstance(e, dict)] if isinstance(events, list) else []
        )
        enriched_events = []

        for event in safe_events:
            enriched = self.process_single_event(event, safe_events, registry_id)
            enriched_events.append(enriched)

        return enriched_events

    def process_single_event(
        self,
        event: Dict[str, Any],
        all_events: List[Dict[str, Any]],
        registry_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Process a single event through truth intelligence.

        Args:
            event: The event to process
            all_events: All events (for conflict detection and matching)
            registry_id: Optional registry reference ID

        Returns:
            Event enriched with truth signals
        """
        truth_signals = self.get_truth_signals(event, all_events, registry_id)

        # Add truth signals to event
        enriched = {**event}
        enriched['truth_intelligence'] = truth_signals

        return enriched

    def get_truth_signals(
        self,
        event: Dict[str, Any],
        all_events: List[Dict[str, Any]],
        registry_id: Optional[str] = None,
        *,
        public_only: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """
        Get comprehensive truth signals for an event.

        Args:
            event: The event to analyze
            all_events: All events for correlation
            registry_id: Optional registry reference ID
            public_only: Override config.public_only for this call

        Returns:
            Dictionary with all truth signals
        """
        enforce_public = self.config.public_only if public_only is None else bool(public_only)
        use_isolated_scorer = bool(enforce_public or self._use_isolated_scorer)

        if not isinstance(event, dict):
            event = {}

        if enforce_public and is_restricted_event_for_public(event, require_explicit_public=False):
            raise PermissionError("Restricted Guptachar record cannot enter public truth intelligence pipeline")

        raw_sources = event.get('sources', [])
        if enforce_public:
            sources = filter_public_sources(raw_sources)
            safe_all_events = filter_public_events(all_events)
        else:
            sources = [s for s in raw_sources if isinstance(s, dict)] if isinstance(raw_sources, list) else []
            safe_all_events = [e for e in all_events if isinstance(e, dict)] if isinstance(all_events, list) else []

        # 1. Truth Classification
        truth_metadata = get_event_truth_metadata(sources)

        # 2. Source Reliability (isolated scorer in public mode avoids cross-boundary state leak)
        source_reliability: Dict[str, Dict[str, Any]] = {}
        precomputed_scores: Dict[str, float] = {}
        if self.config.enable_source_scoring:
            active_scorer = self._source_scorer if use_isolated_scorer else None
            for source in sources:
                sid = str(source.get('source_id') or source.get('source_hash') or 'unknown').strip() or 'unknown'
                meta = get_source_metadata(source, sid, scorer=active_scorer)
                source_reliability[sid] = meta
                precomputed_scores[sid] = meta['reliability_score']

        # 3. Event Matching (uses instance matcher; projects safe metadata in public mode)
        matched_groups: List[Dict[str, Any]] = []
        if self.config.enable_event_matching:
            other_events = [e for e in safe_all_events if e != event]
            candidates = [event] + other_events
            matches = self._event_matcher.match_events(candidates)
            raw_groups = [
                {
                    "group_id": m.group_id,
                    "canonical_event": m.canonical_event,
                    "event_count": len(m.matched_events),
                    "match_score": m.match_score,
                    "match_reasons": m.match_reasons,
                }
                for m in matches
            ]
            matched_groups = _project_groups(raw_groups) if enforce_public else raw_groups

        # 4. Conflict Detection (single pass with complete schema even without registry_id)
        effective_registry_id = registry_id or event.get('registry_reference_id')
        conflict_metadata: Dict[str, Any] = {
            "conflict_flag": False,
            "conflict_types": [],
            "conflicting_fields": [],
            "conflict_count": 0,
            "conflicting_event_count": 0,
        }
        if self.config.enable_conflict_detection and effective_registry_id:
            conflict_events = [event] + [e for e in safe_all_events if e != event] if enforce_public else safe_all_events
            details = self._conflict_detector.detect_conflicts_with_details(
                effective_registry_id,
                conflict_events,
            )
            conflict_metadata = {
                "conflict_flag": bool(details.get("conflict_flag", False)),
                "conflict_types": list(details.get("conflict_types", [])),
                "conflicting_fields": list(details.get("conflicting_fields", [])),
                "conflict_count": int(details.get("conflict_count", 0)),
                "conflicting_event_count": int(details.get("conflicting_event_count", 0)),
            }

        # 5. Truth State Resolution (read-only score lookup avoids double-counting citations)
        truth_state: Dict[str, Any] = {}
        if self.config.enable_truth_resolution:
            if self.config.enable_source_scoring:
                score_lookup: Any = _ReadOnlyScoreLookup(precomputed_scores)
            elif use_isolated_scorer:
                score_lookup = self._source_scorer
            else:
                score_lookup = None
            resolution_engine = TruthStateEngine(
                source_scorer=score_lookup,
                conflict_detector=self._conflict_detector,
            )
            resolution_events = (
                [event] + [e for e in safe_all_events if e != event]
                if enforce_public
                else safe_all_events
            )
            truth_state = resolve_truth_state(
                sources,
                resolution_events,
                effective_registry_id,
                engine=resolution_engine,
            )

        # Combine all signals (preserve all existing keys for backward compatibility)
        return {
            "truth_classification": truth_metadata,
            "source_reliability": source_reliability,
            "event_matching": {
                "is_matched": len(matched_groups) > 0,
                "matched_groups": matched_groups
            },
            "conflict_detection": conflict_metadata,
            "truth_resolution": truth_state,
            "processing_timestamp": self._get_timestamp()
        }

    def _get_timestamp(self) -> str:
        """Get current ISO timestamp."""
        return datetime.now(timezone.utc).isoformat()


def process_event_pipeline(
    events: List[Dict[str, Any]],
    registry_id: Optional[str] = None,
    config: Optional[TruthIntelligenceConfig] = None
) -> List[Dict[str, Any]]:
    """
    Process events through the Truth Intelligence pipeline.

    This is the main entry point for integrating with Seeya's Event Extraction Layer.

    Pipeline Flow:
    Event Extraction (Seeya)
           ↓
    Truth Intelligence Layer
           ↓
    Signal Generator
           ↓
         Bucket

    Args:
        events: Events from Seeya's Event Extraction
        registry_id: Optional registry reference ID
        config: Optional TruthIntelligenceConfig

    Returns:
        Events enriched with truth signals
    """
    layer = TruthIntelligenceLayer(config)
    return layer.process_events(events, registry_id)


# Convenience functions for direct access
def get_event_truth(event: Dict[str, Any], all_events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Get truth signals for a single event.

    Args:
        event: The event to analyze
        all_events: All events for correlation

    Returns:
        Truth signals dictionary
    """
    layer = TruthIntelligenceLayer()
    registry_id = event.get('registry_reference_id')
    return layer.get_truth_signals(event, all_events, registry_id)


def update_verification(source_id: str, verified: bool) -> None:
    """
    Update source verification status for future scoring.

    Args:
        source_id: Source identifier
        verified: Whether reports from this source were verified
    """
    update_source_verification(source_id, verified)
