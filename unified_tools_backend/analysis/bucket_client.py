import os
import uuid
import logging
import json
import re
from threading import Lock

import requests


logger = logging.getLogger(__name__)


class BucketClient:

    _trace_to_artifact = {}
    _lock = Lock()
    _chain_write_lock = Lock()

    # Shared across BucketClient instances in this backend process.
    # This stores ONLY the hash returned by a successful Bucket request.
    _last_response_hash = None

    _trace_id_pattern = re.compile(
        r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$"
    )

    def __init__(self):
        self.base_url = os.getenv("BUCKET_URL")

        if not self.base_url:
            raise RuntimeError(
                "BUCKET_URL is not configured."
            )

    def get_latest_hash(self):
        """
        Fetch the current latest hash from Bucket.

        This is used to initialize the chain when this backend process
        does not yet have a successful locally saved Bucket hash.

        Returns:
            str | None:
                Latest Bucket hash when available.
                None when Bucket reports no latest hash or
                the endpoint cannot be reached.
        """

        try:
            response = requests.get(
                f"{self.base_url}/bucket/latest-hash",
                timeout=15
            )

            response.raise_for_status()

            data = response.json()

            latest_hash = data.get("last_hash")

            logger.info(
                "[BUCKET CHAIN] /latest-hash returned: %s",
                latest_hash
            )

            return latest_hash

        except Exception as exc:
            logger.warning(
                "[BUCKET CHAIN] Unable to fetch latest Bucket hash: %s",
                exc
            )

            return None

    def get_artifact(self, trace_id: str):
        """
        Fetch an artifact from Bucket by trace_id.

        Returns:
            dict | None:
                Stored artifact when found.
                None when Bucket reports an error or artifact is not found.
        """

        if (
            not isinstance(trace_id, str)
            or not self._trace_id_pattern.fullmatch(trace_id.strip())
        ):
            return None

        trace_id = trace_id.strip()

        with self._lock:
            mapped_artifact_id = self._trace_to_artifact.get(trace_id)

        if mapped_artifact_id:
            try:
                response = requests.get(
                    f"{self.base_url}/bucket/artifact/{mapped_artifact_id}",
                    timeout=15
                )

                if response.status_code == 200:
                    data = response.json()

                    if not isinstance(data, dict):
                        raise ValueError(
                            "Bucket artifact response must be an object"
                        )

                    logger.info(
                        "Successfully retrieved artifact for id %s "
                        "(trace_id: %s)",
                        mapped_artifact_id,
                        trace_id
                    )

                    return data

                if response.status_code != 404:
                    response.raise_for_status()

            except Exception as exc:
                logger.warning(
                    "Unable to fetch artifact from Bucket for id %s: %s",
                    mapped_artifact_id,
                    exc
                )

        try:
            response = requests.get(
                f"{self.base_url}/bucket/artifacts",
                params={"trace_id": trace_id},
                timeout=15,
            )

            response.raise_for_status()
            data = response.json()

        except Exception as exc:
            logger.warning(
                "Unable to query Bucket artifacts for trace_id %s: %s",
                trace_id,
                exc,
            )

            return None

        if (
            not isinstance(data, dict)
            or not isinstance(data.get("artifacts"), list)
        ):
            logger.warning(
                "Bucket artifact query returned a malformed response "
                "for trace_id %s",
                trace_id,
            )

            return None

        matches = [
            artifact
            for artifact in data["artifacts"]
            if (
                isinstance(artifact, dict)
                and artifact.get("trace_id") == trace_id
                and isinstance(artifact.get("artifact_id"), str)
                and artifact["artifact_id"]
            )
        ]

        if not matches:
            logger.info(
                "Artifact with trace_id %s not found in Bucket.",
                trace_id,
            )

            return None

        selected_artifact = max(
            matches,
            key=lambda artifact: (
                artifact.get("timestamp_utc") or "",
                artifact["artifact_id"],
            ),
        )

        artifact_id = selected_artifact["artifact_id"]

        try:
            response = requests.get(
                f"{self.base_url}/bucket/artifact/{artifact_id}",
                timeout=15,
            )

            response.raise_for_status()

            artifact = response.json()

            if not isinstance(artifact, dict):
                raise ValueError(
                    "Bucket artifact response must be an object"
                )

        except Exception as exc:
            logger.warning(
                "Unable to fetch artifact from Bucket for id %s: %s",
                artifact_id,
                exc,
            )

            return None

        with self._lock:
            self._trace_to_artifact[trace_id] = artifact_id

        logger.info(
            "Successfully retrieved artifact for id %s (trace_id: %s)",
            artifact_id,
            trace_id,
        )

        return artifact

    def _resolve_parent_hash(self):
        """
        Determine the parent hash for the next Bucket artifact.

        Chain behavior:

        FIRST REQUEST:
            1. Check whether a previous successful Bucket response hash
               already exists in this backend process.
            2. If not, call /bucket/latest-hash.
            3. Use the returned last_hash as parent_hash.
            4. If last_hash is null, use parent_hash=None.

        SUBSEQUENT REQUESTS:
            Always use the hash returned by the previous successful
            Bucket artifact request.

        IMPORTANT:
            A failed request never changes _last_response_hash.
        """

        # --------------------------------------------------
        # Subsequent requests:
        # The successful Bucket response hash is authoritative.
        # Do NOT call /latest-hash again.
        # --------------------------------------------------

        if BucketClient._last_response_hash:
            logger.info(
                "[BUCKET CHAIN] Using previous successful Bucket hash "
                "as parent_hash: %s",
                BucketClient._last_response_hash,
            )

            return BucketClient._last_response_hash

        # --------------------------------------------------
        # First request:
        # Get the current chain head from Bucket.
        # --------------------------------------------------

        latest_hash = self.get_latest_hash()

        logger.info(
            "[BUCKET CHAIN] Initial latest_hash = %s",
            latest_hash
        )

        if latest_hash:
            logger.info(
                "[BUCKET CHAIN] Using Bucket latest_hash as "
                "first parent_hash: %s",
                latest_hash,
            )

            return latest_hash

        # --------------------------------------------------
        # Bucket has no existing chain.
        # --------------------------------------------------

        logger.info(
            "[BUCKET CHAIN] latest_hash is null/unavailable. "
            "Using parent_hash=None for first artifact."
        )

        return None

    def store_artifact(
        self,
        canonical_intelligence: dict
    ):
        """
        Store canonical intelligence in Bucket using a strict
        sequential parent-hash chain.

        Chain:

            First request:
                /latest-hash -> parent_hash

            Successful request:
                Bucket response hash -> next parent_hash

            Next successful request:
                previous response hash -> next parent_hash

        Request behavior:

            - Exactly ONE POST attempt is made.
            - Invalid parent_hash is NOT retried.
            - Failed requests NEVER advance the chain.
            - Only a successful Bucket response can update
              _last_response_hash.
        """

        trace_id = canonical_intelligence.get("trace_id")

        # --------------------------------------------------
        # Serialize chain writes.
        #
        # This prevents two requests in this backend process
        # from using the same parent hash simultaneously.
        # --------------------------------------------------

        with self._chain_write_lock:

            parent_hash = self._resolve_parent_hash()

            artifact_id = str(uuid.uuid4())

            bucket_payload = {
                "artifact_id": artifact_id,
                "trace_id": trace_id,
                "timestamp_utc": canonical_intelligence.get("timestamp"),
                "schema_version": canonical_intelligence.get("schema_version"),
                "source_module_id": "samachar",
                "artifact_type": "canonical_intelligence",
                "parent_hash": parent_hash,
                "payload": canonical_intelligence,
            }

            # --------------------------------------------------
            # Chain debug logging.
            # --------------------------------------------------

            logger.info(
                "[BUCKET CHAIN] Sending artifact."
            )

            print(f"[BUCKET CHAIN] parent_hash_sent={parent_hash}", flush=True)

            logger.info(
                "[BUCKET CHAIN] artifact_id=%s trace_id=%s",
                artifact_id,
                trace_id
            )

            # --------------------------------------------------
            # Calculate payload size for debugging.
            # --------------------------------------------------

            try:
                serialized_payload = json.dumps(
                    bucket_payload,
                    ensure_ascii=False,
                    default=str,
                )

                payload_size_bytes = len(
                    serialized_payload.encode("utf-8")
                )

                logger.info(
                    "Bucket artifact payload size: %.2f MB",
                    payload_size_bytes / (1024 * 1024),
                )

            except Exception as exc:
                logger.warning(
                    "Unable to calculate Bucket payload size: %s",
                    exc,
                )

            # --------------------------------------------------
            # ONE AND ONLY ONE POST REQUEST.
            # --------------------------------------------------

            try:
                response = requests.post(
                    f"{self.base_url}/bucket/artifact",
                    json=bucket_payload,
                    timeout=30,
                )

            except requests.exceptions.RequestException as exc:
                logger.error(
                    "Bucket request failed before receiving a response: %s",
                    exc,
                )

                # Do NOT modify _last_response_hash.
                raise

            # --------------------------------------------------
            # Bucket rejected the artifact.
            #
            # NO RETRY.
            # NO latest-hash refresh.
            # NO chain-state modification.
            # --------------------------------------------------

            if not response.ok:

                logger.error(
                    "[BUCKET CHAIN] Artifact rejected."
                )

                logger.error(
                    "[BUCKET CHAIN] status=%s",
                    response.status_code
                )

                logger.error(
                    "[BUCKET CHAIN] parent_hash_sent=%s",
                    parent_hash
                )

                logger.error(
                    "[BUCKET CHAIN] response=%s",
                    response.text
                )

                # The previous successful hash remains untouched.
                raise requests.HTTPError(
                    (
                        f"Bucket returned {response.status_code}: "
                        f"{response.text}"
                    ),
                    response=response,
                )

        # --------------------------------------------------
        # Parse successful response.
        # --------------------------------------------------

        try:
            resp_json = response.json()

        except ValueError as exc:
            logger.error(
                "Bucket returned a successful HTTP status but "
                "invalid JSON response: %s",
                exc,
            )

            raise RuntimeError(
                "Bucket returned an invalid JSON response."
            ) from exc

        # --------------------------------------------------
        # Process successful response.
        # --------------------------------------------------

        if isinstance(resp_json, dict):

            resp_artifact_id = resp_json.get("artifact_id")

            successful_artifact_id = (
                resp_artifact_id
                or artifact_id
            )

            # --------------------------------------------------
            # Save trace -> artifact mapping only after success.
            # --------------------------------------------------

            if trace_id:

                with self._lock:

                    self._trace_to_artifact[
                        trace_id
                    ] = successful_artifact_id

            # --------------------------------------------------
            # IMPORTANT:
            #
            # Bucket's generated hash becomes the parent hash
            # for the NEXT request.
            # --------------------------------------------------

            generated_hash = resp_json.get("hash")

            if generated_hash:

                BucketClient._last_response_hash = generated_hash

                logger.info(
                    "[BUCKET CHAIN] SUCCESS."
                )

                print(f"[BUCKET CHAIN] Bucket generated hash={generated_hash}", flush=True)

                logger.info(
                    "[BUCKET CHAIN] This hash will be used as "
                    "parent_hash for the next artifact.",
                )

            else:

                logger.warning(
                    "[BUCKET CHAIN] Successful Bucket response "
                    "did not contain a generated hash."
                )

                logger.warning(
                    "[BUCKET CHAIN] The next request will have to "
                    "resolve its parent from /bucket/latest-hash."
                )

        else:

            logger.warning(
                "[BUCKET CHAIN] Bucket artifact response was not "
                "a JSON object."
            )

        logger.info(
            "Artifact stored successfully in Bucket."
        )

        return resp_json