"""Embeddings with fastembed snowflake-arctic-embed-s (384 dims): chunk texts
to BLOBs for storage, and questions to query vectors (with the query prefix).
"""

import numpy as np
import numpy.typing as npt
from fastembed import TextEmbedding

model = TextEmbedding("Snowflake/snowflake-arctic-embed-s")


def embed_chunks(chunk_head_text_list: list[str], batch_size: int = 2) -> list[bytes]:
    """Embed chunk texts ("heading path\\ntext") for storage, one BLOB each.

    Each vector is 384 float32 values (1,536 bytes), in input order. Chunks get
    no prefix. A small batch_size is faster here: every text in a batch is
    padded to the longest one, and our chunks are long.
    """

    batched_vectors = model.embed(documents=chunk_head_text_list, batch_size=batch_size)
    vectors = [vector.astype(np.float32).tobytes() for vector in batched_vectors]
    return vectors


def embed_query(question: str) -> npt.NDArray[np.float32]:
    """Embed a search question as a 384-value float32 vector.

    arctic-embed-s expects questions with its query prefix (fastembed does not
    add it), so the prefix is put in front here; stored chunks have none.
    """
    prefixed_text = (
        "Represent this sentence for searching relevant passages: " + question
    )
    return next(model.embed(prefixed_text)).astype(np.float32)
