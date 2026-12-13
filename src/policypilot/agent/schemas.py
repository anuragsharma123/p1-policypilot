"""Structured output of the agent: a Prediction (answer, citations, reg_refs,
refused) made of Citations (doc_id, version, word-for-word quote).
"""

from pydantic import BaseModel, Field


class Citation(BaseModel):
    """One sentence of evidence copied from a search result"""

    doc_id: str = Field(
        description="the document id exactly as shown in the search result"
    )
    version: int = Field(description="the version number from the same search result ")
    quote: str = Field(
        description="copied word for word from that chunk's text: one sentence, no paraphrasing, no formatting"
    )


class Prediction(BaseModel):
    """PolicyPilot's final answer to one question"""

    answer: str = Field(
        description="a short direct answer; if refusing, one line on why it isn't covered"
    )
    citations: list[Citation] = Field(
        default_factory=list, description="the evidence; empty when refused"
    )
    reg_refs: list[str] = Field(
        default_factory=list,
        description="regulation references like 12 CFR 1005.11(c)(2); empty list if none.",
    )
    refused: bool = Field(
        description="true only when the documents don't cover the question"
    )
