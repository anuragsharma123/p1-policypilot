from policypilot.ingest.pipeline import run_baseline


def test_baseline_counts():
    files, versions, logs = run_baseline()

    assert len(files) == 496
    assert len(versions) == 486
    assert len(logs) == 53
