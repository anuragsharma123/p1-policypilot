"""Document graph (option A): rule-based links between document versions.

Each link goes from a version to a document it names: another bank document
(by doc_id) or a regulation section (e.g. "1005.11" -> REG-E-1005.11). Its
kind comes from the verbs in the same sentence: supersedes, retires, changes,
or mentions. Links belong to versions, so the as-of filter applies to them too.
"""

import re
import sqlite3

DOC_REF = re.compile(r"\b[A-Z]{2,}(?:-[A-Z0-9]+)*-\d+[A-Z]?\b")
REG_REF = re.compile(r"\b(1005|1026|229)\.(\d+)")
TEXT_SPLIT = re.compile(r"(?<=[.!?])\s+")
RETIRE = re.compile(r"\b(retir|rescind)\w*", re.IGNORECASE)
SUPERSEDE = re.compile(r"\b(supersed|replac)\w*", re.IGNORECASE)
CHANGE_VERB = re.compile(r"\b(overrid|amend|updat|supplement)\w*", re.IGNORECASE)
REG_PREFIX = {"1005": "REG-E", "1026": "REG-Z", "229": "REG-CC"}


def extract_links(doc_id: str, text: str, known_ids: set[str]) -> list[tuple[str, str]]:
    """Links found in one chunk of doc_id: sorted, unique (target, kind) pairs.

    Only targets in known_ids count, never doc_id itself, so look-alike ids
    (COVID-19, SOP-212) and regulation sections we do not have are dropped.
    The strongest verb in the sentence sets the kind of every id in it.
    """
    sentences = TEXT_SPLIT.split(text)
    kept: list[tuple[str, str]] = []
    for sentence in sentences:
        kind = "mentions"
        if SUPERSEDE.search(sentence):
            kind = "supersedes"
        elif RETIRE.search(sentence):
            kind = "retires"
        elif CHANGE_VERB.search(sentence):
            kind = "changes"
        for ref in DOC_REF.findall(sentence):
            if ref and ref != doc_id and ref in known_ids:
                kept.append((ref, kind))

        for m in REG_REF.finditer(sentence):
            part = m.group(1)
            prefix = REG_PREFIX[part]
            section = m.group(2)
            ref = f"{prefix}-{part}.{section}"
            if ref and ref != doc_id and ref in known_ids:
                kept.append((ref, "cites_regulation"))

    return sorted(set(kept))


def load_links(conn: sqlite3.Connection) -> int:
    """Rebuild the links table from every bank document's chunks; return its size.

    Regulations are skipped as sources (they cite each other thousands of
    times). Safe to run again: the table is cleared first, and a link found
    in several chunks is stored once.
    """
    known_ids = {row[0] for row in conn.execute("SELECT doc_id FROM document")}

    doc_chunk_details = conn.execute(
        "SELECT c.chunk_id, c.text, v.version_id, v.doc_id  FROM chunks c JOIN versions v ON v.version_id = c.version_id WHERE doc_id NOT LIKE 'REG-%'",
    ).fetchall()

    conn.execute(
        "DELETE FROM links",
    )

    chunk_collection: list[tuple[str, str, str, int]] = []
    for chunk_id, text, version_id, doc_id in doc_chunk_details:
        extracted_link = extract_links(doc_id, text, known_ids)
        for to_doc_id, kind in extracted_link:
            collection_tuple = (version_id, to_doc_id, kind, chunk_id)
            chunk_collection.append(collection_tuple)

    conn.executemany(
        "INSERT or IGNORE INTO links (from_version_id, to_doc_id, kind, chunk_id) VALUES (?, ?, ?, ?)",
        chunk_collection,
    )
    conn.commit()
    return conn.execute("SELECT COUNT(*) FROM links").fetchone()[0]
