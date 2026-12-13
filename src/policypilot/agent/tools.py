"""Tools the agent can call: search_policies, as-of vector search over the
chunks of the versions in force on the question's date.
"""

import sqlite3

from langchain.tools import ToolRuntime, tool

from policypilot.agent.state import QuestionContext
from policypilot.search.search import vector_search

DB_PATH = "out/policypilot.db"


@tool
def search_policies(
    query: str, runtime: ToolRuntime[QuestionContext], as_of: str | None = None
) -> str:
    """Search policy documents in force on the question's date.

    Returns up to 5 passages. Each starts with a header line naming the
    doc_id, version and heading path to cite; the passage text below it is
    unchanged, so quotes can be copied from it word for word.

    Args:
        query: What to look for, in plain words, e.g. "acknowledge a new
            dispute claim". Rephrase and search again if the results miss.
        as_of: Optional date 'YYYY-MM-DD'. Leave it out to use the question's
            date. Set it only to check another date, e.g. when a rule started
            or whether it applied later.
    """
    date = as_of or runtime.context.as_of
    conn = sqlite3.connect(DB_PATH)
    search_results = vector_search(conn, query, date, k=5)
    conn.close()
    response_text: list[str] = []
    if not search_results:
        return f"No documents in force on {date}"
    for hit in search_results:
        response_text.append(f"{hit.doc_id} v{hit.version} {hit.heading}\n{hit.text}")
    return "\n\n".join(response_text)
