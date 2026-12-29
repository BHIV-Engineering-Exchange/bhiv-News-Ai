from contextvars import ContextVar
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional
import uuid

from analysis.news_intelligence_service import NewsIntelligenceService
from analysis.text_chunker import TextChunker
from runtime.replay_store import ReplayStore

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from truth_intelligence.pipeline_integration import (  # noqa: E402
    TruthIntelligenceConfig,
    TruthIntelligenceLayer,
    format_conflict_flags_output,
    format_event_match_output,
    format_source_reliability_output,
    normalize_public_truth_outputs,
)

_ACTIVE_MANUAL_SOURCE: ContextVar[str] = ContextVar(
    "_ACTIVE_MANUAL_SOURCE", default="operator"
)


class ManualIntelligenceService:
    """
    Handles operator-submitted manual intelligence.

    This service:
    - accepts manual text intelligence
    - generates a Samachar trace ID
    - preserves source provenance
    - invokes the existing Samachar intelligence engine
    - safely processes large text using bounded chunks
    - returns canonical structured intelligence

    Vision Runtime is NOT invoked for manual input.
    """

    SCHEMA_VERSION = "1.0.0"

    # Keep NLP input safely below spaCy's default 1,000,000
    # character limit.
    NLP_CHUNK_THRESHOLD = 900_000

    # Process large documents sequentially in bounded chunks.
    NLP_CHUNK_SIZE = 50_000

    # Small overlap helps prevent entities from being lost
    # when they occur across chunk boundaries.
    NLP_CHUNK_OVERLAP = 500

    def __init__(self, *, nlp_chunk_threshold: int | None = None):
        self.intelligence_service = NewsIntelligenceService()
        self.nlp_chunk_threshold = self.NLP_CHUNK_THRESHOLD if nlp_chunk_threshold is None else nlp_chunk_threshold

    @staticmethod
    def _build_truth_event(
        *,
        trace_id: str,
        timestamp: str,
        content: str,
        clean_source: str,
        intelligence_result: Any,
        is_public_scope: bool,
    ) -> Dict[str, Any]:
        """Build a normalized event payload for TruthIntelligenceLayer."""
        safe_result = intelligence_result if isinstance(intelligence_result, dict) else {}
        validated_entities = safe_result.get("validated_entities")
        if not isinstance(validated_entities, dict):
            validated_entities = {}

        entities: List[str] = []
        for field in ("names", "organizations", "locations"):
            values = validated_entities.get(field)
            if isinstance(values, list):
                entities.extend(str(v) for v in values if isinstance(v, str) and v.strip())

        locations = validated_entities.get("locations")
        primary_location = (
            str(locations[0]).strip()
            if isinstance(locations, list) and locations and isinstance(locations[0], str)
            else ""
        )

        source_entry: Dict[str, Any] = {
            "source_id": clean_source,
            "source_url": clean_source,
            "source_type": "unknown",
        }
        event_classification = (
            {
                "route": "samachar",
                "sensitivity_level": "public",
                "is_sensitive": False,
            }
            if is_public_scope
            else {
                "route": "guptachar",
                "sensitivity_level": "restricted",
                "is_sensitive": True,
            }
        )

        return {
            "event_id": trace_id,
            "trace_id": trace_id,
            "title": "",
            "content": content,
            "timestamp": timestamp,
            "location": primary_location,
            "entities": entities,
            "source_id": clean_source,
            "sources": [source_entry],
            "classification": event_classification,
        }

    def _run_truth_intelligence(
        self,
        *,
        trace_id: str,
        timestamp: str,
        content: str,
        clean_source: str,
        intelligence_result: Any,
        is_public_scope: bool,
        related_events: Optional[List[Dict[str, Any]]] = None,
        registry_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Invoke the existing TruthIntelligenceLayer once with strict boundary isolation.
        Uses an isolated scorer per invocation so restricted Guptachar submissions
        can never affect public Samachar source reliability state or citation counts.
        """
        event_payload = self._build_truth_event(
            trace_id=trace_id,
            timestamp=timestamp,
            content=content,
            clean_source=clean_source,
            intelligence_result=intelligence_result,
            is_public_scope=is_public_scope,
        )
        candidate_events = [event_payload]
        if is_public_scope and isinstance(related_events, list):
            # TruthIntelligenceLayer(public_only=True) also fail-closes restricted siblings
            candidate_events.extend(related_events)

        layer = TruthIntelligenceLayer(
            TruthIntelligenceConfig(
                public_only=is_public_scope,
                isolate_scorer=True,
            )
        )
        try:
            truth_signals = layer.get_truth_signals(
                event_payload,
                candidate_events,
                registry_id=registry_id,
                public_only=is_public_scope,
            )
        except Exception:
            truth_signals = {}

        safe_signals = truth_signals if isinstance(truth_signals, dict) else {}
        source_reliability = format_source_reliability_output(
            safe_signals.get("source_reliability"),
            default_source_id=clean_source,
        )
        event_match = format_event_match_output(safe_signals.get("event_matching"))
        conflict_flags = format_conflict_flags_output(safe_signals.get("conflict_detection"))
        return {
            "truth_intelligence": safe_signals,
            "source_reliability": source_reliability,
            "event_match": event_match,
            "conflict_flags": conflict_flags,
        }

    def _process_intelligence_text(self, content: str) -> dict:
        """
        Process intelligence safely for both normal and large inputs.

        Small inputs:
            Process normally using the existing intelligence engine.

        Large inputs:
            Split into bounded chunks and process sequentially.
            This prevents a huge document from being passed to
            spaCy/NER in a single operation.
        """
        source = _ACTIVE_MANUAL_SOURCE.get()
        print(
            f"[SAMACHAR CHUNK DEBUG] Incoming intelligence text: "
            f"{len(content)} characters"
        )

        if len(content) <= self.nlp_chunk_threshold:
            intelligence_input = {
                "title": "",
                "source": source,
                "content": content,
                "publication_date": "",
            }

            return self.intelligence_service.process(
                intelligence_input,
                scraping_time=0,
            )

        chunk_results = []

        for chunk in TextChunker.chunks(
            content,
            chunk_size=self.NLP_CHUNK_SIZE,
            overlap=self.NLP_CHUNK_OVERLAP,
        ):
            print(
                f"[SAMACHAR CHUNK DEBUG] Processing chunk: "
                f"{len(chunk)} characters"
            )
            intelligence_input = {
                "title": "",
                "source": source,
                "content": chunk,
                "publication_date": "",
            }

            result = self.intelligence_service.process(
                intelligence_input,
                scraping_time=0,
            )

            chunk_results.append(result)

        return self._aggregate_results(chunk_results)

    def _aggregate_results(self, results: list) -> dict:
        """
        Aggregate intelligence results produced from multiple chunks.

        The NewsIntelligenceService returns:

        validated_entities
        classification
        evidence
        confidence
        processing_trace
        rejected_entities

        Entity lists are merged and deduplicated.

        Classification, evidence and confidence are preserved
        from the first successful chunk and supplemented with
        chunk-processing metadata.
        """

        if not results:
            return {
                "validated_entities": {
                    "names": [],
                    "organizations": [],
                    "locations": [],
                    "dates": [],
                },
                "classification": {},
                "evidence": [],
                "confidence": {},
                "processing_trace": {
                    "status": "SUCCESS",
                    "steps": [],
                    "processing_time": {},
                },
                "rejected_entities": [],
            }

        if len(results) == 1:
            result = results[0]

            result["processing_trace"] = {
                **result.get("processing_trace", {}),
                "chunk_processing": {
                    "enabled": False,
                    "chunk_count": 1,
                    "chunk_size": self.NLP_CHUNK_SIZE,
                    "chunk_overlap": self.NLP_CHUNK_OVERLAP,
                },
            }

            return result

        # --------------------------------------------------
        # Entity aggregation
        # --------------------------------------------------

        entity_fields = [
            "names",
            "organizations",
            "locations",
            "dates",
        ]

        aggregated_entities = {
            "names": [],
            "organizations": [],
            "locations": [],
            "dates": [],
        }

        for result in results:
            validated_entities = result.get(
                "validated_entities",
                {},
            )

            for field in entity_fields:
                values = validated_entities.get(field, [])

                if isinstance(values, list):
                    aggregated_entities[field].extend(values)

        # Deduplicate while preserving original order.
        for field in entity_fields:
            seen = set()
            unique_values = []

            for value in aggregated_entities[field]:
                try:
                    marker = repr(value)

                    if marker not in seen:
                        seen.add(marker)
                        unique_values.append(value)

                except Exception:
                    unique_values.append(value)

            aggregated_entities[field] = unique_values

        # --------------------------------------------------
        # Rejected entity aggregation
        # --------------------------------------------------

        rejected_entities = []

        for result in results:
            values = result.get(
                "rejected_entities",
                [],
            )

            if isinstance(values, list):
                rejected_entities.extend(values)

        seen_rejected = set()
        unique_rejected = []

        for value in rejected_entities:
            try:
                marker = repr(value)

                if marker not in seen_rejected:
                    seen_rejected.add(marker)
                    unique_rejected.append(value)

            except Exception:
                unique_rejected.append(value)

        # --------------------------------------------------
        # Evidence aggregation
        # --------------------------------------------------

        evidence = []

        for result in results:
            chunk_evidence = result.get(
                "evidence",
                [],
            )

            if isinstance(chunk_evidence, list):
                evidence.extend(chunk_evidence)
            elif chunk_evidence:
                evidence.append(chunk_evidence)

        # Deduplicate evidence while preserving order.
        seen_evidence = set()
        unique_evidence = []

        for item in evidence:
            try:
                marker = repr(item)

                if marker not in seen_evidence:
                    seen_evidence.add(marker)
                    unique_evidence.append(item)

            except Exception:
                unique_evidence.append(item)

        # --------------------------------------------------
        # Classification
        # --------------------------------------------------

        classifications = []

        for result in results:
            classification = result.get(
                "classification"
            )

            if classification:
                classifications.append(classification)

        if classifications:
            primary_classification = classifications[0]
        else:
            primary_classification = {}

        # --------------------------------------------------
        # Confidence
        # --------------------------------------------------

        confidences = []

        for result in results:
            confidence = result.get(
                "confidence"
            )

            if confidence:
                confidences.append(confidence)

        if confidences:
            primary_confidence = confidences[0]
        else:
            primary_confidence = {}

        # --------------------------------------------------
        # Processing trace
        # --------------------------------------------------

        processing_times = {}

        for result in results:
            trace = result.get(
                "processing_trace",
                {},
            )

            times = trace.get(
                "processing_time",
                {}
            )

            if isinstance(times, dict):
                for key, value in times.items():
                    if isinstance(value, (int, float)):
                        processing_times[key] = (
                            processing_times.get(key, 0)
                            + value
                        )

        processing_trace = {
            "status": "SUCCESS",
            "steps": [
                "Large Text Chunking",
                "Entity Extraction",
                "Validation",
                "Classification",
                "Evidence",
                "Confidence",
            ],
            "processing_time": processing_times,
            "chunk_processing": {
                "enabled": True,
                "chunk_count": len(results),
                "chunk_size": self.NLP_CHUNK_SIZE,
                "chunk_overlap": self.NLP_CHUNK_OVERLAP,
            },
        }

        # --------------------------------------------------
        # Final aggregated intelligence
        # --------------------------------------------------

        return {
            "validated_entities": aggregated_entities,
            "classification": primary_classification,
            "evidence": unique_evidence,
            "confidence": primary_confidence,
            "processing_trace": processing_trace,
            "rejected_entities": unique_rejected,
        }

    def process(
        self,
        content: str,
        source: str = "operator",
        *,
        access_scope: tuple[str, ...] = ("public",),
    ) -> dict:
        """
        Process manual/operator intelligence.
        """

        if not isinstance(content, str):
            raise ValueError(
                "Manual intelligence content must be a string"
            )

        clean_content = content.strip()

        if not clean_content:
            raise ValueError(
                "Manual intelligence content cannot be empty"
            )

        clean_source = str(source or "").strip() or "operator"

        # --------------------------------------------------
        # Deterministic full-input fingerprint
        # --------------------------------------------------

        input_fingerprint = (
            "sha256:"
            + hashlib.sha256(
                clean_content.encode("utf-8")
            ).hexdigest()
        )

        # --------------------------------------------------
        # Replay lookup
        # --------------------------------------------------

        # Keep the content fingerprint stable while isolating submission provenance.
        replay_scope = ("manual", *access_scope, clean_source)
        replay_record = ReplayStore.get(input_fingerprint, scope=replay_scope)

        if replay_record is not None:
            return self._replay_result(replay_record)

        # --------------------------------------------------
        # Generate trace
        # --------------------------------------------------

        trace_id = (
            f"SAM-{uuid.uuid4()}"
        )

        timestamp = (
            datetime.now(
                timezone.utc
            ).isoformat()
        )

        # --------------------------------------------------
        # Intelligence processing
        # --------------------------------------------------

        is_public_scope = (
            bool(access_scope)
            and str(access_scope[0]).strip().lower() == "public"
        )

        source_token = _ACTIVE_MANUAL_SOURCE.set(clean_source)
        try:
            intelligence_result = self._process_intelligence_text(clean_content)
        finally:
            _ACTIVE_MANUAL_SOURCE.reset(source_token)

        if not isinstance(intelligence_result, dict):
            intelligence_result = {
                "validated_entities": {
                    "names": [],
                    "organizations": [],
                    "locations": [],
                    "dates": [],
                },
                "classification": {},
                "evidence": [],
                "confidence": {},
                "processing_trace": {
                    "status": "SUCCESS",
                    "steps": [],
                    "processing_time": {},
                },
                "rejected_entities": [],
            }

        truth_outputs = self._run_truth_intelligence(
            trace_id=trace_id,
            timestamp=timestamp,
            content=clean_content,
            clean_source=clean_source,
            intelligence_result=intelligence_result,
            is_public_scope=is_public_scope,
        )

        # --------------------------------------------------
        # Canonical intelligence
        # --------------------------------------------------

        canonical_intelligence = {
            "schema_version": self.SCHEMA_VERSION,

            "trace_id": trace_id,

            "timestamp": timestamp,

            "source": {
                "input_type": "manual",
                "source_system": "samachar",
                "submitted_by": clean_source,
            },

            "provenance": {
                "origin": "operator_manual",

                "processed_by": [
                    "samachar",
                ],

                "vision_runtime_invoked": False,

                "vision_replay_id": None,

                "input_fingerprint": (
                    input_fingerprint
                ),

                "normalization": {
                    "content_trimmed": (
                        content != clean_content
                    ),

                    "source_normalized": (
                        source != clean_source
                    ),
                },
            },

            "intelligence": intelligence_result,

            "truth_intelligence": truth_outputs["truth_intelligence"],

            "source_reliability": truth_outputs["source_reliability"],

            "event_match": truth_outputs["event_match"],

            "conflict_flags": truth_outputs["conflict_flags"],

            "processing_trace": {
                "status": "SUCCESS",

                "steps": [
                    "Manual Ingestion",
                    "Samachar Intelligence",
                    "Truth Intelligence",
                    "Canonical Mapping",
                ],

                "large_text_processing": (
                    intelligence_result
                    .get(
                        "processing_trace",
                        {}
                    )
                    .get(
                        "chunk_processing",
                        {},
                    )
                    if isinstance(intelligence_result.get("processing_trace"), dict)
                    else {}
                ),
            },

            "downstream": {
                "target_system": "svacs",
                "ready_for_processing": True,
            },

            "replay": {
                "status": "MISS",

                "input_fingerprint": (
                    input_fingerprint
                ),

                "original_trace_id": trace_id,
            },

            "errors": [],
        }

        # --------------------------------------------------
        # Save replay record
        # --------------------------------------------------

        saved_record = ReplayStore.save(
            input_fingerprint=input_fingerprint,
            trace_id=trace_id,
            input_type="manual",
            schema_version=self.SCHEMA_VERSION,
            result=canonical_intelligence,
            scope=replay_scope,
        )
        if saved_record["trace_id"] != trace_id:
            return self._replay_result(saved_record)
        return canonical_intelligence

    @staticmethod
    def _replay_result(record: dict) -> dict:
        result = record["result"]
        if isinstance(result, dict):
            source_meta = result.get("source") if isinstance(result.get("source"), dict) else {}
            default_source = str(source_meta.get("submitted_by") or "operator")
            normalized = normalize_public_truth_outputs(result, default_source_id=default_source)
            result["source_reliability"] = normalized["source_reliability"]
            result["event_match"] = normalized["event_match"]
            result["conflict_flags"] = normalized["conflict_flags"]
        result["replay"] = {
            "status": "HIT",
            "input_fingerprint": record["input_fingerprint"],
            "original_trace_id": record["trace_id"],
        }
        return result
