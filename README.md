# PolicyPilot

An assistant for a bank's disputes team that answers policy questions **for a given date**, cites the exact document version and a word-for-word quote, and refuses when the documents do not cover the question.

DataSense AI Launchpad · Sprint 1 · Project 1. The original problem page is in [docs/COURSE_README.md](docs/COURSE_README.md).

**Demo video:** [PolicyPilot demo (Google Drive)](https://drive.google.com/file/d/1h5_h2uiWMaGWtaQrcmpeTOC1j_QbB-kj/view?usp=sharing)

| Deliverable | File |
|---|---|
| Predictions for the 117 public questions | [submission/predictions.jsonl](submission/predictions.jsonl) |
| Architecture | [submission/ARCHITECTURE.md](submission/ARCHITECTURE.md) |
| Evaluation report | [submission/EVAL_REPORT.md](submission/EVAL_REPORT.md) |
| Change feed log | [submission/changes_applied.md](submission/changes_applied.md) |
| Design rules | [docs/Design_Notes.md](docs/Design_Notes.md) |

## Setup

Needs Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
echo "ANTHROPIC_API_KEY=sk-ant-..." > .env   # git-ignored; used only by `ask` and the eval
```

## One command to ingest

```bash
uv run policypilot ingest
```

Builds `out/policypilot.db` (SQLite) from `data/` and then applies the three change releases in `changes/`:

1. walk and classify every file, read its header, reconcile it with the registry, link versions with `valid_from` / `valid_to`;
2. read the body, cut it into chunks at headings or about 300 words, embed each chunk locally (fastembed, no API cost);
3. apply `changes/release-01..03` (UPSERT / RETIRE / DELETE), log every decision to `recon_log`, and write `submission/changes_applied.md`.

It takes about 4 minutes on a laptop, mostly embedding. Use `--force` to rebuild an existing DB and `--no-changes` to stop after the baseline.

## One command to ask

```bash
uv run policypilot ask "How quickly must Claims Intake acknowledge a new dispute claim?" --as-of 2026-11-23
```

Prints the answer as one submission line: `answer`, `citations` (doc_id, version, quote), `reg_refs`, `refused`. Every quote is checked word for word against the cited version; quotes that fail are dropped, and the answer becomes a refusal when none is left. Haiku is the default model; pass `--model anthropic:claude-sonnet-5-5` for Sonnet.

## Evaluation

```bash
uv run policypilot eval                               # next 20 unanswered questions -> submission/predictions.jsonl
uv run policypilot eval --batches 6 --out submission/runs/06_final_haiku.jsonl   # all 117, 20 per batch
uv run python -m policypilot.eval.recall 5            # recall@5 of the search alone (no API calls)
```

The runner works in batches of 20 so each batch can be checked before spending more, and resumes where it stopped. Results and analysis: [submission/EVAL_REPORT.md](submission/EVAL_REPORT.md).

## Tests

```bash
uv run pytest            # free tests (no API calls, no model download)
uv run pytest -m llm     # 4 tests that call Claude
uv run pytest -m slow    # full ingest with the real embedding model
```

## How it works

| Step | Code | What it does |
|---|---|---|
| Ingest | `src/policypilot/ingest/`, `reader/` | file headers and bodies for docx, pdf, md, html and eml; registry reconcile; version links |
| Store | `src/policypilot/store/` | SQLite: `document`, `versions`, `physical_file`, `chunks` (with embeddings), `runs`, `recon_log` |
| Search | `src/policypilot/search/` | keeps only versions in force on the as-of date (`valid_from <= as_of < valid_to`), then vector search |
| Agent | `src/policypilot/agent/` | LangChain `create_agent` with a `search_policies` tool, structured `Prediction` output |
| Eval | `src/policypilot/eval/` | quote check, submission lines, batches, recall@k |
| Change feed | `src/policypilot/change_feed/` | applies release events; the event wins over the file header; replaced files are kept with `deleted_on` |

Details and the reasons behind each choice: [submission/ARCHITECTURE.md](submission/ARCHITECTURE.md) and [docs/Design_Notes.md](docs/Design_Notes.md).
