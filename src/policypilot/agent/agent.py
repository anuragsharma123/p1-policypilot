"""The PolicyPilot agent: LangChain create_agent with the search tool, the
system prompt, the default model and the per-run config (recursion limit).
"""

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain.agents.structured_output import ToolStrategy

from policypilot.agent.schemas import Prediction
from policypilot.agent.state import QuestionContext
from policypilot.agent.tools import search_policies

DEFAULT_MODEL = "anthropic:claude-haiku-4-5-20251001"
SYSTEM_PROMPT = """You are Policy Pilot agent. You will answer questions asked based on the documents returned by search_policies. 
    Always search before answering; quote word for word from the search results; cite the doc_id and version
    shown in the header line; refuse when the results don't cover the question; no facts that aren't in the results.
    To check when a rule started or whether it applied at another date, call search_policies again with that as_of.
"""

load_dotenv()


def build_agent(model=DEFAULT_MODEL):
    """Build the PolicyPilot agent: one create_agent call (LangGraph runtime).

    Claude answers with search_policies as its only tool, reads the question's
    as_of date from QuestionContext, and must return a Prediction; ToolStrategy
    sends a validation error back to the model so it retries instead of the run
    failing. No checkpointer: every question is answered independently.
    """
    return create_agent(
        model=model,
        tools=[search_policies],
        system_prompt=SYSTEM_PROMPT,
        context_schema=QuestionContext,
        response_format=ToolStrategy(
            schema=Prediction,
            handle_errors="That was not a valid Prediction. Return exactly one object matching the schema",
        ),
    )


def run_config(step_limit=20):
    """Config for one question; recursion_limit stops a looping agent.

    One model call plus one tool call is about two steps, so 20 leaves room for
    several searches and the final structured answer.
    """
    return {"recursion_limit": step_limit}
