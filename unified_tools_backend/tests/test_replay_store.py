from runtime.replay_store import ReplayStore


def test_replay_store(tmp_path, monkeypatch):
    monkeypatch.setenv("REPLAY_STORE_PATH", str(tmp_path / "replay_store.json"))
    ReplayStore.clear()

    fingerprint = (
        "sha256:test-fingerprint"
    )

    original_result = {
        "schema_version": "1.0.0",
        "trace_id": "SAM-TEST-001",
        "source": {
            "input_type": "manual"
        },
    }

    first_record = ReplayStore.save(
        input_fingerprint=fingerprint,
        trace_id="SAM-TEST-001",
        input_type="manual",
        schema_version="1.0.0",
        result=original_result,
    )

    assert (
        first_record["trace_id"]
        == "SAM-TEST-001"
    )

    assert ReplayStore.count() == 1

    replay_record = ReplayStore.get(
        fingerprint
    )

    assert replay_record is not None

    assert (
        replay_record["trace_id"]
        == "SAM-TEST-001"
    )

    assert (
        replay_record["result"]
        == original_result
    )

    duplicate_result = {
        "schema_version": "1.0.0",
        "trace_id": "SAM-TEST-002",
    }

    duplicate_record = ReplayStore.save(
        input_fingerprint=fingerprint,
        trace_id="SAM-TEST-002",
        input_type="manual",
        schema_version="1.0.0",
        result=duplicate_result,
    )

    assert (
        duplicate_record["trace_id"]
        == "SAM-TEST-001"
    )

    assert ReplayStore.count() == 1


def test_replay_store_persists_across_restarts(tmp_path, monkeypatch):
    store_file = tmp_path / "replay_store.json"
    monkeypatch.setenv("REPLAY_STORE_PATH", str(store_file))
    ReplayStore.clear()

    fingerprint = "sha256:persist-fingerprint"
    original_result = {
        "schema_version": "1.0.0",
        "trace_id": "SAM-PERSIST-001",
        "source": {"input_type": "manual"},
    }

    ReplayStore.save(
        input_fingerprint=fingerprint,
        trace_id="SAM-PERSIST-001",
        input_type="manual",
        schema_version="1.0.0",
        result=original_result,
    )
    assert store_file.is_file()

    # Simulate a process restart by clearing the in-memory cache without deleting disk state.
    ReplayStore._records.clear()
    ReplayStore._loaded_path = None

    assert ReplayStore.count() == 1
    reloaded = ReplayStore.get(fingerprint)
    assert reloaded is not None
    assert reloaded["trace_id"] == "SAM-PERSIST-001"
    assert reloaded["result"] == original_result
