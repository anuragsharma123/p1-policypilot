from langchain.agents import create_agent

DEFAULT_MODEL = "anthropic:claude-haiku-4-5-20251001"

agent = create_agent(
    model=DEFAULT_MODEL,
    tools=[],
    system_prompt="You are Policy Pilot agent. You will answer questions asked based on Files provided.",
)
