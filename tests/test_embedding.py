import numpy as np

from policypilot.embedding.embedding import embed_chunks, embed_query

DIMS = 384


def test_embed_chunks_one_blob_per_text():
    vectors = embed_chunks(["A > B\nfirst text", "C\nsecond text", "D\nthird"])
    assert len(vectors) == 3
    assert all(isinstance(v, bytes) for v in vectors)
    assert all(len(v) == DIMS * 4 for v in vectors)  # 384 float32 = 1,536 bytes


def test_embed_chunks_empty_list():
    assert embed_chunks([]) == []


def test_embed_chunks_blob_reads_back_as_float32():
    blob = embed_chunks(["A\nsome text"])[0]
    vec = np.frombuffer(blob, dtype=np.float32)
    assert vec.shape == (DIMS,)
    assert abs(float(np.linalg.norm(vec)) - 1.0) < 1e-3  # model output is normalised


def test_embed_chunks_keeps_order():
    texts = ["A\nalpha", "B\nbeta"]
    one_by_one = [embed_chunks([t])[0] for t in texts]
    together = embed_chunks(texts)
    for a, b in zip(one_by_one, together):
        assert np.allclose(
            np.frombuffer(a, dtype=np.float32),
            np.frombuffer(b, dtype=np.float32),
            atol=1e-5,
        )


def test_embed_query_shape_and_type():
    q = embed_query("how many business days to resolve a dispute?")
    assert isinstance(q, np.ndarray)
    assert q.shape == (DIMS,)
    assert q.dtype == np.float32


def test_embed_query_adds_prefix():
    # same text without the prefix must give a different vector
    question = "how many business days to resolve a dispute?"
    plain = np.frombuffer(embed_chunks([question])[0], dtype=np.float32)
    assert not np.allclose(embed_query(question), plain, atol=1e-3)


def test_relevant_chunk_scores_higher():
    q = embed_query("how many business days to resolve a dispute?")
    relevant_text = (
        "WI-011 — Calculating business days > Procedure\n"
        "Count business days in ClaimTrack, excluding weekends and holidays."
    )
    relevant, other = (
        np.frombuffer(b, dtype=np.float32)
        for b in embed_chunks([relevant_text, "Page history\nv1 published."])
    )
    assert float(q @ relevant) > float(q @ other)
