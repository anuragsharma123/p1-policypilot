import numpy as np
import numpy.typing as npt
from fastembed import TextEmbedding

model = TextEmbedding("Snowflake/snowflake-arctic-embed-s")


def embed_chunks(chunk_head_text_list: list[str], batch_size: int = 2) -> list[bytes]:

    batched_vectors = model.embed(documents=chunk_head_text_list, batch_size=batch_size)
    vectors = [vector.astype(np.float32).tobytes() for vector in batched_vectors]
    return vectors


def embed_query(question: str) -> npt.NDArray[np.float32]:
    prefixed_text = (
        "Represent this sentence for searching relevant passages: " + question
    )
    return next(model.embed(prefixed_text)).astype(np.float32)
