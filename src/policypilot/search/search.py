"""As-of search: keep only chunks of versions in force on the date
(valid_from <= as_of < valid_to), then rank them by vector similarity.
"""

import numpy as np

from policypilot.embedding.embedding import embed_query
from policypilot.model import Hit


def in_force_chunks(conn, as_of: str) -> list[tuple]:
    """Return the chunks of every version in force on as_of ('YYYY-MM-DD').

    In force means valid_from <= as_of < valid_to, with a NULL valid_to meaning
    still in force. A version with no valid_from never matches (NULL <= ? is
    not true), so it is never searched. Each row is
    (doc_id, version, heading, seq, text, embedding); embedding is last.
    """
    return conn.execute(
        """
      SELECT v.doc_id, v.version, c.heading, c.seq, c.text, c.embedding 
      FROM versions AS v
      JOIN chunks AS c ON c.version_id = v.version_id
      WHERE v.valid_from <= ?
        AND (v.valid_to IS NULL OR v.valid_to > ?)
      """,
        (as_of, as_of),
    ).fetchall()


def vector_search(
    conn, question: str, as_of: str, k: int = 5, max_per_doc: int | None = 2
) -> list[Hit]:
    """Return the k in-force chunks closest in meaning to the question.

    The question is embedded once (with the query prefix); every in-force
    chunk vector is stacked into one matrix, and matrix @ question gives one
    cosine score per chunk (the vectors are normalised). Row i of the matrix
    is row i of the SQL result, so score i belongs to that chunk. Returns []
    when nothing is in force on as_of.
    """
    matching_embedding = in_force_chunks(conn, as_of)
    if not matching_embedding:
        return []
    embedded_question = embed_query(question)

    vectors = [np.frombuffer(row[-1], dtype=np.float32) for row in matching_embedding]
    stacked_vectors = np.stack(vectors)
    scores = stacked_vectors @ embedded_question
    position = np.argsort(scores)[::-1]
    doc_chunk_count: dict[str, int] = {}
    kept: list[int] = []
    for pos in position:
        doc_id = matching_embedding[pos][0]
        count = doc_chunk_count.get(doc_id, 0)
        if max_per_doc is None or count < max_per_doc:
            kept.append(pos)
            doc_chunk_count[doc_id] = count + 1
            if len(kept) == k:
                break

    return [
        Hit(
            doc_id=matching_embedding[i][0],
            version=matching_embedding[i][1],
            heading=matching_embedding[i][2],
            seq=matching_embedding[i][3],
            text=matching_embedding[i][4],
            score=float(scores[i]),
        )
        for i in kept
    ]
