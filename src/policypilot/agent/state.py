"""Per-question context passed to the agent and its tools (the as-of date)."""

from dataclasses import dataclass


@dataclass
class QuestionContext:
    """Run-scoped context for one question, fixed for the whole run.

    as_of ('YYYY-MM-DD') is the date the question is answered for. Tools read
    it from runtime.context; the model never sees or changes it.
    """

    as_of: str
