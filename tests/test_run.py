import json

import pytest
from langgraph.errors import GraphRecursionError

from policypilot.agent.schemas import Citation, Prediction
from policypilot.eval import run
from policypilot.eval.run import check_quotes, run_batch, to_line
from policypilot.store.db import create_db

GOOD = Citation(
    doc_id="POL-1", version=1, quote="Acknowledge every claim within 1 business day."
)
GOOD_2 = Citation(
    doc_id="POL-1", version=1, quote="Escalate fraud claims to the supervisor."
)
INVENTED = Citation(
    doc_id="POL-1", version=1, quote="Acknowledge every claim within 5 days."
)
WRONG_VERSION = Citation(doc_id="POL-1", version=2, quote=GOOD.quote)


def _make_db(path):
    """One document, version 1 holds both real quotes; version 2 has other text."""
    conn = create_db(path)
    conn.execute("INSERT INTO document VALUES ('POL-1', 'Policy', 'policy')")
    conn.executemany(
        "INSERT INTO versions (version_id, doc_id, version, valid_from, valid_to)"
        " VALUES (?, 'POL-1', ?, ?, ?)",
        [("v1", 1, "2020-01-01", "2022-01-01"), ("v2", 2, "2022-01-01", None)],
    )
    conn.executemany(
        "INSERT INTO chunks (version_id, seq, heading, text) VALUES (?, ?, ?, ?)",
        [
            (
                "v1",
                0,
                "Intake",
                "Acknowledge every claim within 1 business day. Log it.",
            ),
            ("v1", 1, "Fraud", "Escalate fraud claims to the supervisor."),
            ("v2", 0, "Intake", "Acknowledge every claim within 2 business days."),
        ],
    )
    conn.commit()
    return conn


@pytest.fixture
def conn(tmp_path):
    conn = _make_db(tmp_path / "small.db")
    yield conn
    conn.close()


def _prediction(citations: list[Citation], refused: bool = False) -> Prediction:
    return Prediction(
        answer="Within 1 business day.", citations=citations, refused=refused
    )


def test_all_quotes_real_keeps_everything(conn):
    prediction = _prediction([GOOD, GOOD_2])
    checked, dropped = check_quotes(conn, prediction)
    assert checked == prediction
    assert dropped == 0


def test_invented_quote_is_dropped_and_rest_kept(conn):
    checked, dropped = check_quotes(conn, _prediction([GOOD, INVENTED]))
    assert checked.citations == [GOOD]
    assert checked.refused is False
    assert checked.answer == "Within 1 business day."
    assert dropped == 1


def test_quote_from_another_version_is_dropped(conn):
    checked, dropped = check_quotes(conn, _prediction([GOOD, WRONG_VERSION]))
    assert checked.citations == [GOOD]
    assert dropped == 1


def test_version_glued_to_doc_id_is_read_as_the_doc_id(conn):
    # the model copied "POL-1 v1" from the search header line
    glued = GOOD.model_copy(update={"doc_id": "POL-1 v1"})
    checked, dropped = check_quotes(conn, _prediction([glued]))
    assert checked.citations == [GOOD]
    assert checked.refused is False
    assert dropped == 0


def test_a_different_version_suffix_is_not_stripped(conn):
    # "POL-1 v2" with version 1 is not a repeat of the version: keep it as is
    mixed = GOOD.model_copy(update={"doc_id": "POL-1 v2"})
    checked, dropped = check_quotes(conn, _prediction([mixed]))
    assert checked.refused is True
    assert dropped == 1


def test_all_quotes_fail_becomes_refusal(conn):
    checked, dropped = check_quotes(conn, _prediction([INVENTED, WRONG_VERSION]))
    assert checked.refused is True
    assert checked.citations == []
    assert checked.answer == "No verifiable source found in the policy documents."
    assert dropped == 2


def test_answer_without_citations_becomes_refusal(conn):
    checked, dropped = check_quotes(conn, _prediction([]))
    assert checked.refused is True
    assert dropped == 0


def test_claude_refusal_is_returned_as_is(conn):
    prediction = Prediction(answer="Not covered.", citations=[], refused=True)
    checked, dropped = check_quotes(conn, prediction)
    assert checked == prediction
    assert dropped == 0


def test_input_prediction_is_not_changed(conn):
    prediction = _prediction([GOOD, INVENTED])
    check_quotes(conn, prediction)
    assert prediction.citations == [GOOD, INVENTED]
    assert prediction.refused is False


def test_quote_check_ignores_spacing_and_bold(conn):
    loose = Citation(
        doc_id="POL-1",
        version=1,
        quote="Escalate  **fraud** claims\nto the supervisor.",
    )
    checked, dropped = check_quotes(conn, _prediction([loose]))
    assert checked.citations == [loose]
    assert dropped == 0


def test_quote_check_is_case_sensitive(conn):
    shouted = Citation(
        doc_id="POL-1", version=1, quote="ESCALATE fraud claims to the supervisor."
    )
    checked, dropped = check_quotes(conn, _prediction([GOOD, shouted]))
    assert checked.citations == [GOOD]
    assert dropped == 1


# --- to_line ---

QUESTION = {
    "id": "Q001",
    "question": "How quickly must Claims Intake acknowledge a new dispute claim?",
    "as_of": "2026-11-23",
    "answer": "ANSWER KEY - must not leak",
    "citations": [{"doc_id": "KEY", "version": 9, "quote": "key quote"}],
    "qtype": "fact",
}


def test_to_line_has_the_submission_fields_in_order():
    line = to_line(QUESTION, _prediction([GOOD]))
    assert list(line) == ["id", "answer", "as_of", "citations", "reg_refs", "refused"]


def test_to_line_takes_id_and_as_of_from_the_question():
    line = to_line(QUESTION, _prediction([GOOD]))
    assert line["id"] == "Q001"
    assert line["as_of"] == "2026-11-23"


def test_to_line_never_copies_the_answer_key():
    line = to_line(QUESTION, _prediction([GOOD]))
    assert line["answer"] == "Within 1 business day."
    assert line["citations"] == [GOOD.model_dump()]
    assert "qtype" not in line and "question" not in line


def test_to_line_is_json_serializable():
    prediction = Prediction(
        answer="Within 1 business day.",
        citations=[GOOD, GOOD_2],
        reg_refs=["12 CFR 1005.11(c)(2)"],
        refused=False,
    )
    back = json.loads(json.dumps(to_line(QUESTION, prediction)))
    assert back["citations"][0] == {
        "doc_id": "POL-1",
        "version": 1,
        "quote": GOOD.quote,
    }
    assert back["reg_refs"] == ["12 CFR 1005.11(c)(2)"]
    assert back["refused"] is False


def test_to_line_for_a_refusal():
    refusal = Prediction(answer="Not covered by the documents.", refused=True)
    line = to_line(QUESTION, refusal)
    assert line["refused"] is True
    assert line["citations"] == []
    assert line["reg_refs"] == []


# --- run_batch: fake agents, no Claude call ---


class FakeAgent:
    """Stands in for the real agent: returns the given Predictions in order.

    An exception in the list is raised instead, like a looping agent would.
    """

    def __init__(self, *results):
        self.results = list(results)
        self.questions = []
        self.contexts = []

    def invoke(self, messages, context, config):
        self.questions.append(messages["messages"][0]["content"])
        self.contexts.append(context)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return {"structured_response": result}


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    """A tmp project folder: 4 questions, a small DB, no predictions yet."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "eval").mkdir()
    questions = [
        {
            "id": f"Q00{i}",
            "question": f"question {i}",
            "as_of": "2021-06-01",
            "answer": "KEY",
        }
        for i in (1, 2, 4, 5)
    ]
    (tmp_path / "eval" / "questions_public.jsonl").write_text(
        "".join(json.dumps(q) + "\n" for q in questions)
    )
    (tmp_path / "out").mkdir()
    _make_db(tmp_path / "out" / "policypilot.db").close()
    return tmp_path


def _use_agent(monkeypatch, agent):
    monkeypatch.setattr(run, "build_agent", lambda: agent)


def _written(workdir) -> list[dict]:
    path = workdir / "submission" / "predictions.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_run_batch_writes_one_line_per_question(workdir, monkeypatch):
    _use_agent(monkeypatch, FakeAgent(_prediction([GOOD]), _prediction([GOOD_2])))
    run_batch(2)
    lines = _written(workdir)
    assert [line["id"] for line in lines] == ["Q001", "Q002"]
    assert lines[0]["citations"] == [GOOD.model_dump()]
    assert lines[0]["as_of"] == "2021-06-01"


def test_run_batch_sends_only_the_question_text(workdir, monkeypatch):
    agent = FakeAgent(_prediction([GOOD]))
    _use_agent(monkeypatch, agent)
    run_batch(1)
    assert agent.questions == ["question 1"]


def test_next_batch_continues_where_the_last_stopped(workdir, monkeypatch):
    _use_agent(monkeypatch, FakeAgent(_prediction([GOOD]), _prediction([GOOD])))
    run_batch(2)
    _use_agent(monkeypatch, FakeAgent(_prediction([GOOD]), _prediction([GOOD])))
    run_batch(2)
    assert [line["id"] for line in _written(workdir)] == [
        "Q001",
        "Q002",
        "Q004",
        "Q005",
    ]


def test_finished_run_answers_nothing_more(workdir, monkeypatch):
    _use_agent(monkeypatch, FakeAgent(*[_prediction([GOOD])] * 4))
    run_batch(20)
    _use_agent(monkeypatch, FakeAgent())  # any call would fail: no results left
    run_batch(20)
    assert len(_written(workdir)) == 4


def test_invented_quote_is_dropped_before_writing(workdir, monkeypatch):
    _use_agent(monkeypatch, FakeAgent(_prediction([GOOD, INVENTED])))
    run_batch(1)
    assert _written(workdir)[0]["citations"] == [GOOD.model_dump()]


def test_looping_agent_still_writes_a_refusal_and_goes_on(workdir, monkeypatch):
    _use_agent(
        monkeypatch,
        FakeAgent(GraphRecursionError("limit"), _prediction([GOOD])),
    )
    run_batch(2)
    first, second = _written(workdir)
    assert first["id"] == "Q001" and first["refused"] is True
    assert first["citations"] == []
    assert second["id"] == "Q002" and second["refused"] is False


def test_other_errors_stop_the_batch_and_keep_saved_lines(workdir, monkeypatch):
    _use_agent(
        monkeypatch,
        FakeAgent(_prediction([GOOD]), RuntimeError("API down"), _prediction([GOOD])),
    )
    with pytest.raises(RuntimeError):
        run_batch(3)
    assert [line["id"] for line in _written(workdir)] == ["Q001"]


def test_summary_counts(workdir, monkeypatch, capsys):
    refusal = Prediction(answer="Not covered.", refused=True)
    _use_agent(
        monkeypatch,
        FakeAgent(_prediction([GOOD, INVENTED]), refusal, GraphRecursionError("limit")),
    )
    run_batch(3)
    summary = capsys.readouterr().out.splitlines()[-1]
    assert "answered: 3" in summary
    assert "pending: 1" in summary
    assert "answer_refused: 2" in summary
    assert "answer_dropped: 1" in summary


# --- run_batch with ids / out_path / db_path (per-release eval runs) ---


def test_run_batch_with_ids_answers_only_those_in_file_order(workdir, monkeypatch):
    _use_agent(monkeypatch, FakeAgent(_prediction([GOOD]), _prediction([GOOD])))
    out = workdir / "submission" / "runs" / "r1.jsonl"
    run_batch(ids=["Q005", "Q002"], out_path=out)
    lines = [json.loads(line) for line in out.read_text().splitlines()]
    assert [line["id"] for line in lines] == ["Q002", "Q005"]


def test_run_batch_out_path_leaves_the_submission_file_alone(workdir, monkeypatch):
    _use_agent(
        monkeypatch, FakeAgent(_prediction([GOOD]), GraphRecursionError("limit"))
    )
    out = workdir / "submission" / "runs" / "r1.jsonl"
    run_batch(ids=["Q001", "Q002"], out_path=out)
    assert len(out.read_text().splitlines()) == 2  # the loop refusal goes here too
    assert not (workdir / "submission" / "predictions.jsonl").exists()


def test_run_batch_with_ids_resumes_in_its_own_file(workdir, monkeypatch):
    out = workdir / "submission" / "runs" / "r1.jsonl"
    _use_agent(monkeypatch, FakeAgent(_prediction([GOOD])))
    run_batch(n=1, ids=["Q002", "Q004"], out_path=out)
    _use_agent(monkeypatch, FakeAgent(_prediction([GOOD])))
    run_batch(ids=["Q002", "Q004"], out_path=out)
    ids = [json.loads(line)["id"] for line in out.read_text().splitlines()]
    assert ids == ["Q002", "Q004"]


def test_run_batch_passes_db_path_to_the_agent_context(workdir, monkeypatch):
    _make_db(workdir / "out" / "eval_r1.db").close()
    agent = FakeAgent(_prediction([GOOD]))
    _use_agent(monkeypatch, agent)
    run_batch(
        ids=["Q001"],
        out_path=workdir / "r1.jsonl",
        db_path=workdir / "out" / "eval_r1.db",
    )
    assert [c.db_path for c in agent.contexts] == [str(workdir / "out" / "eval_r1.db")]
    assert agent.contexts[0].as_of == "2021-06-01"


def test_run_batch_default_db_is_the_real_db(workdir, monkeypatch):
    agent = FakeAgent(_prediction([GOOD]))
    _use_agent(monkeypatch, agent)
    run_batch(n=1)
    assert agent.contexts[0].db_path == "out/policypilot.db"
