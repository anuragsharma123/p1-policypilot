from policypilot.model import Block, Chunk


def count_words(chunk_text: list[str]):
    """Count the words in a list of texts."""
    return len(" ".join(chunk_text).split())


def chunk_blocks(blocks: list[Block], v: tuple[str, int]) -> list[Chunk]:
    """Group one version's blocks into chunks, in order.

    A chunk is closed when a heading arrives or when it already holds 300 words;
    blocks are never split. Each chunk keeps the heading it sits under ('' when
    there is none, e.g. PDFs), its position (seq) and the version key
    (doc_id, version) it belongs to. Headings themselves are not chunk text.
    """
    chunk_list: list[Chunk] = []
    chunk_text = []
    current_heading = ""
    for block in blocks:
        if block.kind == "heading" and len(chunk_text) == 0:  # start of chunk
            current_heading = block.text
        elif block.kind == "heading" or count_words(chunk_text) >= 300:  # end of chunk
            if len(chunk_text) > 0:  # create a chunk obj
                chunk_list.append(
                    Chunk(
                        text="\n".join(chunk_text),
                        heading=current_heading,
                        seq=len(chunk_list),
                        version_key=v,  # (v.doc_id, v.version),
                    )
                )
                chunk_text = []
                if block.kind == "heading":  # if heading set next header text
                    current_heading = block.text
                else:  # store everything else
                    chunk_text.append(block.text)
        else:  # store everything else
            chunk_text.append(block.text)
    if len(chunk_text) > 0:
        chunk_list.append(
            Chunk(
                text="\n".join(chunk_text),
                heading=current_heading,
                seq=len(chunk_list),
                version_key=v,  # (v.doc_id, v.version),
            )
        )
    return chunk_list
