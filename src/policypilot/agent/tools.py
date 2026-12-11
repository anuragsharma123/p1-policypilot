import sqlite3

from langchain.tools import ToolRuntime, tool

from policypilot.agent.state import QuestionContext
from policypilot.search.search import vector_search

DB_PATH = "out/policypilot.db"


@tool
def search_policies(
    query: str, runtime: ToolRuntime[QuestionContext], as_of: str | None = None
) -> str:
    """Search policy documents in force on the question's date."""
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
