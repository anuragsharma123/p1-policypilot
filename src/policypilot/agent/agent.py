"""The PolicyPilot agent: LangChain create_agent with its tools (policy search,
case lookup, day counting), the system prompt, the default model and the
per-run config (recursion limit).
"""

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain.agents.middleware import ToolCallLimitMiddleware
from langchain.agents.structured_output import ToolStrategy

from policypilot.agent.schemas import Prediction
from policypilot.agent.state import QuestionContext
from policypilot.agent.tools import (
    add_days,
    count_days,
    get_case,
    related_documents,
    search_policies,
)

DEFAULT_MODEL = "anthropic:claude-haiku-4-5-20251001"
SYSTEM_PROMPT = """You are Policy Pilot agent. You will answer questions asked based on the tool results (policy documents and case data). 
    Always search before answering. Quote word for word, one complete sentence exactly as written from the search results. Cite the doc_id and version
    shown in the header line. Refuse when the results don't cover the question. No facts that aren't in the tool results.
    To check when a rule started or whether it applied at another date, call search_policies again with that as_of. 
    A document in force that announces a change effective later does not change the answer before that later date.
    Decide by date first, if conflict then decide by authority. The order of authority is defined as Law > Policy > Standard > Procedure > Work instruction / Job aid. 
    A later memo or bulletin wins only when it explicitly changes or overrides and only from its effective date. 
    If a question names a document, search once more for later memos, bulletins to ensure whether a later document changed it.
    You can search at most 4 times; if nothing relevant is found, refuse it as "Policy does not cover...".  Name the source followed in a conflict, and the reason 
    Use get_case for a named case and count_days/add_days for any day counting; never count days yourself. When a question names a document, call related_documents to see later memos or bulletins that change it.
"""

load_dotenv()
MAX_SEARCHES = 4
MAX_GRAPH_CALLS = 2


def build_agent(model=DEFAULT_MODEL):
    """Build the PolicyPilot agent: one create_agent call (LangGraph runtime).

    Claude answers with search_policies, get_case, count_days and add_days,
    reads the question's
    as_of date from QuestionContext, and must return a Prediction; ToolStrategy
    sends a validation error back to the model so it retries instead of the run
    failing. No checkpointer: every question is answered independently.
    search_policies is capped at MAX_SEARCHES calls per question (ToolCallLimitMiddleware); further calls are
    blocked and the agent must answer or refuse.
    """
    return create_agent(
        model=model,
        tools=[search_policies, get_case, count_days, add_days, related_documents],
        system_prompt=SYSTEM_PROMPT,
        context_schema=QuestionContext,
        middleware=[
            ToolCallLimitMiddleware(
                tool_name="search_policies",
                run_limit=MAX_SEARCHES,
                exit_behavior="continue",
            ),
            ToolCallLimitMiddleware(
                tool_name="related_documents",
                run_limit=MAX_GRAPH_CALLS,
                exit_behavior="continue",
            ),
        ],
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
