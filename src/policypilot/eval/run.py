import sqlite3

from policypilot.agent.schemas import Citation, Prediction
from policypilot.eval.recall import findable


def check_quotes(
    conn: sqlite3.Connection, prediction: Prediction
) -> tuple[Prediction, int]:
    """Keep only citations whose quote is word for word in the cited version.

    Returns the checked Prediction (a copy) and how many citations were dropped.
    If no citation survives, including an answer that gave none, the prediction
    becomes a refusal (Design_Notes rule 15(b)). A prediction Claude already
    refused is returned as it is.
    """

    kept: list[Citation] = []
    # if claude refused it, return as it is
    if prediction.refused:
        return (prediction, 0)

    for citation in prediction.citations:
        matched_answer = findable(conn, citation.model_dump())
        if matched_answer:
            kept.append(citation)

    dropped = len(prediction.citations) - len(kept)
    if len(kept) == 0:
        return (
            prediction.model_copy(
                update={
                    "refused": True,
                    "citations": kept,
                    "answer": "No verifiable source found in the policy documents.",
                }
            ),
            dropped,
        )

    return (prediction.model_copy(update={"citations": kept}), dropped)
