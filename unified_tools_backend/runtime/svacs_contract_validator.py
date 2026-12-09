from datetime import datetime, timedelta
from math import isfinite


class SVACSContractValidator:
    """Validate Samachar structured intelligence against frozen SVACS v1."""

    ALLOWED_SOURCE_TYPES = {"image", "manual", "satellite_feed"}
    ALLOWED_VESSEL_CLASSES = {"cargo", "tanker", "patrol", "fishing", "submarine", "unknown"}
    REQUIRED_FIELDS = {
        "trace_id",
        "source_type",
        "vessel_class",
        "confidence_score",
        "vision_confidence",
        "ocr_results",
        "visual_features",
        "dimensions_estimate",
        "ais_data",
        "timestamp_utc",
    }

    @classmethod
    def validate(cls, payload: dict) -> dict:
        errors = cls._validate_payload(payload)
        return {"valid": not errors, "contract_version": "1.0.0", "errors": errors}

    @classmethod
    def _validate_payload(cls, payload: dict) -> list[str]:
        if not isinstance(payload, dict):
            return ["SVACS payload must be an object"]

        missing_fields = cls.REQUIRED_FIELDS - payload.keys()
        if missing_fields:
            return [f"Missing required field: {field}" for field in sorted(missing_fields)]

        errors = []
        trace_id = payload["trace_id"]
        if not isinstance(trace_id, str) or not trace_id.startswith("SAM-") or not trace_id[4:].strip():
            errors.append("trace_id must be a Samachar trace identifier")

        source_type = payload["source_type"]
        if not isinstance(source_type, str) or source_type not in cls.ALLOWED_SOURCE_TYPES:
            errors.append("source_type is not supported by SVACS contract v1")

        vessel_class = payload["vessel_class"]
        if not isinstance(vessel_class, str) or vessel_class not in cls.ALLOWED_VESSEL_CLASSES:
            errors.append("vessel_class is outside the SVACS vessel taxonomy")

        cls._validate_score(payload["confidence_score"], "confidence_score", errors)
        if payload["vision_confidence"] is not None:
            cls._validate_score(payload["vision_confidence"], "vision_confidence", errors)
        cls._validate_ocr(payload["ocr_results"], errors)

        visual_features = payload["visual_features"]
        if not isinstance(visual_features, list):
            errors.append("visual_features must be an array")
        elif any(not isinstance(feature, str) for feature in visual_features):
            errors.append("visual_features entries must be strings")

        cls._validate_nullable_fields(
            payload, "dimensions_estimate", ("length_m", "beam_m"), errors
        )
        cls._validate_nullable_fields(
            payload, "ais_data", ("mmsi", "speed_knots"), errors, text_fields=("mmsi",)
        )

        if not cls._is_utc_timestamp(payload["timestamp_utc"]):
            errors.append("timestamp_utc must be a valid ISO-8601 UTC timestamp")

        return errors

    @classmethod
    def _validate_ocr(cls, ocr_results, errors: list[str]) -> None:
        if not isinstance(ocr_results, list):
            errors.append("ocr_results must be an array")
            return

        for index, result in enumerate(ocr_results):
            field = f"ocr_results[{index}]"
            if not isinstance(result, dict):
                errors.append(f"{field} must be an object")
                continue

            if result.keys() - {"text", "confidence"}:
                errors.append(f"{field} contains unsupported fields")
            text = result.get("text")
            if not isinstance(text, str):
                errors.append(f"{field}.text must be a string")
            elif not text.strip():
                errors.append(f"{field}.text cannot be empty")
            cls._validate_score(result.get("confidence"), f"{field}.confidence", errors)

    @classmethod
    def _validate_nullable_fields(
        cls, payload: dict, name: str, fields: tuple[str, ...], errors: list[str], *,
        text_fields: tuple[str, ...] = (),
    ) -> None:
        value = payload[name]
        if not isinstance(value, dict):
            errors.append(f"{name} must be an object")
            return

        for field in fields:
            if field not in value:
                errors.append(f"{name}.{field} is required")
            elif value[field] is not None:
                if field in text_fields:
                    if not isinstance(value[field], str):
                        errors.append(f"{name}.{field} must be a string or null")
                elif not cls._is_number(value[field]):
                    errors.append(f"{name}.{field} must be a finite number or null")

    @classmethod
    def _validate_score(cls, value, field: str, errors: list[str]) -> None:
        if not cls._is_number(value):
            errors.append(f"{field} must be a finite number")
        elif not 0.0 <= value <= 1.0:
            errors.append(f"{field} must be between 0.0 and 1.0")

    @staticmethod
    def _is_number(value) -> bool:
        return type(value) is int or (isinstance(value, float) and isfinite(value))

    @staticmethod
    def _is_utc_timestamp(value) -> bool:
        if not isinstance(value, str):
            return False
        if value.endswith("Z"):
            value = value[:-1] + "+00:00"
        try:
            return datetime.fromisoformat(value).utcoffset() == timedelta(0)
        except ValueError:
            return False
