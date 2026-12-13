"""PolicyPilot: as-of policy search and a cited-answer agent for disputes ops."""


def main() -> None:
    """Entry point for `uv run policypilot` (see policypilot.cli)."""
    from policypilot.cli import main as cli_main

    raise SystemExit(cli_main())
