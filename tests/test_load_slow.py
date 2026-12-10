"""Full load with the real embedding model (several minutes).

Skipped by default; run with: uv run pytest -m slow
"""

import numpy as np
import pytest

from policypilot.ingest.pipeline import run_baseline
from policypilot.store.db import create_db
from policypilot.store.load import load

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def real_db(tmp_path_factory):
    conn = create_db(tmp_path_factory.mktemp("db") / "policypilot.db")
    load(conn, *run_baseline())
    yield conn
    conn.close()


def test_every_chunk_has_a_real_vector(real_db):
    rows = real_db.execute(
        "SELECT COUNT(*), SUM(embedding IS NULL), MIN(length(embedding)),"
        " MAX(length(embedding)) FROM chunks"
    ).fetchone()
    assert rows == (8019, 0, 1536, 1536)


def test_vectors_are_normalised_and_not_all_the_same(real_db):
    blobs = [b for (b,) in real_db.execute("SELECT embedding FROM chunks LIMIT 50")]
    vecs = np.stack([np.frombuffer(b, dtype=np.float32) for b in blobs])
    assert np.allclose(np.linalg.norm(vecs, axis=1), 1.0, atol=1e-3)
    assert len({b for b in blobs}) > 1
