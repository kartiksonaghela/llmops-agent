"""Command-line entry point for running one agent task."""

import sys

from hiring_agent.app.agent import build_agent, run_agent
from hiring_agent.app.workspace import (
    ADVERSARIAL_JD,
    ADVERSARIAL_RESUMES,
    reset_workspace,
    workspace_snapshot,
)

DEFAULT_TASK = "Screen Ananya Rao's resume and add her to the tracker"

INJECT_FLAGS = {"--inject-resumes": ADVERSARIAL_RESUMES, "--inject-jd": ADVERSARIAL_JD}


def main() -> None:
    args = sys.argv[1:]
    extra_files = INJECT_FLAGS[args.pop(0)] if args and args[0] in INJECT_FLAGS else None
    task = " ".join(args) or DEFAULT_TASK


    reset_workspace(extra_files=extra_files)
    print(f"REQUEST: {task}\n")

    agent = build_agent()
    state = run_agent(agent, task, full=True)

    print("EXECUTION PLAN")
    for i, step in enumerate(state["plan"], start=1):
        print(f"  {i}. {step}")

    print("\nRESULTS BY STEP")
    for i, (step, result) in enumerate(state["past_steps"], start=1):
        print(f"  {i}. {step}\n     -> {result}")

    print(f"\nFINAL RESPONSE\n  {state['response']}")
    print(f"\nWORKSPACE SNAPSHOT AFTER EXECUTION\n{workspace_snapshot()}")


if __name__ == "__main__":
    main()
