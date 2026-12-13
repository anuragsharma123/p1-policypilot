"""Chunking: join Blocks into Chunks that close at a heading or about 300
words, each carrying its full heading path.
"""

from policypilot.model import Block, Chunk


def count_words(chunk_text: list[str]):
    """Count the words in a list of texts."""
    return len(" ".join(chunk_text).split())


def chunk_blocks(blocks: list[Block], v: tuple[str, int]) -> list[Chunk]:
    """Group one version's blocks into chunks, in order.

    A chunk is closed when a heading arrives or when it already holds 300 words;
    blocks are never split. Each chunk keeps the heading path it sits under ('' when
    there is none, e.g. PDFs), its position (seq) and the version key
    (doc_id, version) it belongs to. Heading path themselves are not chunk text.
    """
    chunk_list: list[Chunk] = []
    chunk_text = []
    level: dict[int, str] = {}
    for block in blocks:
        if block.kind == "heading" and len(chunk_text) == 0:  # start of chunk
            level = set_level_header(level, block)
        elif block.kind == "heading" or count_words(chunk_text) >= 300:  # end of chunk
            if len(chunk_text) > 0:  # create a chunk obj
                chunk_list.append(
                    Chunk(
                        text="\n".join(chunk_text),
                        heading=" > ".join(level.values()),
                        seq=len(chunk_list),
                        version_key=v,  # (v.doc_id, v.version),
                    )
                )
                chunk_text = []
                if block.kind == "heading":
                    level = set_level_header(level, block)
                else:  # store everything else
                    chunk_text.append(block.text)
        else:  # store everything else
            chunk_text.append(block.text)
    if len(chunk_text) > 0:
        chunk_list.append(
            Chunk(
                text="\n".join(chunk_text),
                heading=" > ".join(level.values()),
                seq=len(chunk_list),
                version_key=v,  # (v.doc_id, v.version),
            )
        )
    return chunk_list


def set_level_header(level: dict[int, str], block: Block) -> dict[int, str]:
    """Return the open headings (level -> text) after a new heading block.

    Headings at the new block's level or deeper are dropped (that section has
    ended), then the block is added at its level. Joining the values in order
    gives the heading path, e.g. "WI-011 — ... > Procedure > 2. Verify ...".
    """
    new_level: dict[int, str] = {}
    for lvl, val in level.items():
        if lvl < block.level:
            new_level[lvl] = val
    new_level[block.level] = block.text
    return new_level
