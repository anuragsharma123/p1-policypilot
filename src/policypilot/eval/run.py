"""Eval runner: ask the agent each question, drop quotes that are not word for
word in the cited version, and append one submission line per question.

Runs in batches, resumes from the output file, and turns an agent loop into
a refusal. ids / out_path / db_path run a chosen set of questions against
another DB (the per-release before/after runs).
"""

import json
import sqlite3
from pathlib import Path

from langgraph.errors import GraphRecursionError

from policypilot.agent.agent import build_agent, run_config
from policypilot.agent.schemas import Citation, Prediction
from policypilot.agent.state import QuestionContext
from policypilot.eval.recall import findable

QUESTIONS = Path("eval/questions_public.jsonl")
REAL_DB = Path("out/policypilot.db")
SUBMISSION_FILE = Path("submission/predictions.jsonl")


def check_quotes(
    conn: sqlite3.Connection, prediction: Prediction
) -> tuple[Prediction, int]:
    """Keep only citations whose quote is word for word in the cited version.

    A doc_id with the version glued on ("DOP-211 v1" for version 1) is read
    as "DOP-211". Returns the checked Prediction (a copy) and how many
    citations were dropped.
    If no citation survives, including an answer that gave none, the prediction
    becomes a refusal (Design_Notes rule 15(b)). A prediction Claude already
    refused is returned as it is.
    """

    kept: list[Citation] = []
    # if claude refused it, return as it is
    if prediction.refused:
        return (prediction, 0)

    for citation in prediction.citations:
        # the search header reads "DOP-211 v1 …", and the model sometimes
        # copies "DOP-211 v1" as the doc_id; drop the version it repeats
        suffix = f" v{citation.version}"
        if citation.doc_id.endswith(suffix):
            citation = citation.model_copy(
                update={"doc_id": citation.doc_id.removesuffix(suffix)}
            )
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


def to_line(q: dict, prediction: Prediction) -> dict:
    """One predictions.jsonl record: id and as_of from the question, the rest from the prediction."""
    json_data: dict = {}
    json_data["id"] = q["id"]
    json_data["answer"] = prediction.answer
    json_data["as_of"] = q["as_of"]
    json_data["citations"] = [c.model_dump() for c in prediction.citations]
    json_data["reg_refs"] = prediction.reg_refs
    json_data["refused"] = prediction.refused
    return json_data


def answer_question(agent, q: dict, db_path: Path = REAL_DB) -> Prediction:
    """Ask the agent one question with its as_of date; return its Prediction.

    Only the question text and as_of are sent, never the answer key.
    """
    result = agent.invoke(
        {"messages": [{"role": "user", "content": q["question"]}]},
        context=QuestionContext(as_of=q["as_of"], db_path=db_path),
        config=run_config(),
    )
    return result["structured_response"]


def read_jsonl(path: Path = QUESTIONS) -> list[dict]:
    """Read a JSON Lines file into a list of dicts, skipping blank lines."""
    rows = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:  # skip blank lines
                rows.append(json.loads(line))
    return rows


def write_jsonl(final_answer: str, output_path: Path = SUBMISSION_FILE):
    """Append one already-serialized line to output_path (folder created if needed)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "a", encoding="utf-8") as f:
        f.write(final_answer)


def run_batch(
    n: int = 20,
    ids: list[str] | None = None,
    out_path: Path = SUBMISSION_FILE,
    db_path: Path = REAL_DB,
):
    """Answer up to n questions and append one line each to out_path.

    Questions already in out_path are skipped, so a stopped run resumes. With
    ids, only those questions are asked (in the questions file's order).
    db_path is used for the quote check and the agent's search tool. An agent
    loop (GraphRecursionError) is written as a refusal and the batch goes on;
    any other error stops the batch, keeping the lines already written.
    Prints a one-line summary at the end.
    """
    questions = read_jsonl()
    agent = build_agent()
    final_answer = []
    refused_cnt = 0
    dropped_cnt = 0
    answered_questions = set()
    if out_path.exists():
        answered_questions = {p["id"] for p in read_jsonl(out_path)}
    if ids is not None:
        question_queue = [
            q for q in questions if q["id"] in ids and q["id"] not in answered_questions
        ][:n]
    else:
        question_queue = [q for q in questions if q["id"] not in answered_questions][:n]
    conn = sqlite3.connect(db_path)
    for row in question_queue:
        try:
            llm_result = answer_question(agent, row, str(db_path))
            matching_cite, dropped = check_quotes(conn, llm_result)
            final_line = to_line(row, matching_cite)
            write_jsonl(json.dumps(final_line) + "\n", out_path)
            final_answer.append(final_line)
            dropped_cnt += dropped
            if matching_cite.refused:
                refused_cnt += 1
        except GraphRecursionError as e:
            failed_predicate = Prediction(
                refused=True,
                citations=[],
                answer="Agent ran out of steps to answer this question",
            )
            failed_answer = to_line(row, failed_predicate)
            refused_cnt += 1
            final_answer.append(failed_answer)
            write_jsonl(json.dumps(failed_answer) + "\n", out_path)
            print(f"error msg {e}")

    if ids is not None:
        total_questions = len(ids)
    else:
        total_questions = len(questions)
    answered_questions_cnt = len(final_answer) + len(answered_questions)
    pending_questions = total_questions - answered_questions_cnt
    print(
        f"Total Questions: {total_questions} answered: {answered_questions_cnt} pending: {pending_questions} answer_refused: {refused_cnt} answer_dropped: {dropped_cnt}"
    )
    conn.close()


if __name__ == "__main__":
    run_batch()
