"""Run the golden-task evaluation suite."""

import argparse
import os
import sys

from dotenv import load_dotenv

load_dotenv()

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

if not os.getenv("OPENAI_API_KEY") and os.getenv("AICREDITS_API_KEY"):
    os.environ["OPENAI_API_KEY"] = os.environ["AICREDITS_API_KEY"]
if not os.getenv("OPENAI_BASE_URL") and os.getenv("AICREDITS_BASE_URL"):
    os.environ["OPENAI_BASE_URL"] = os.environ["AICREDITS_BASE_URL"]

from deepeval.dataset import EvaluationDataset
from deepeval.evaluate.configs import AsyncConfig, DisplayConfig
from deepeval.integrations.langchain import CallbackHandler
from deepeval.test_case import LLMTestCase

from hiring_agent.evals.adherence_judge import adherence_test_case
from hiring_agent.evals.metrics import (
    ADHERENCE_JUDGE,
    JUDGE_MODEL,
    PLAN_QUALITY_JUDGE,
    TOOL_CORRECTNESS,
    make_plan_adherence_judge,
    make_plan_quality_judge,
    make_tool_correctness,
    make_trace_metrics,
)
from hiring_agent.evals.plan_judge import plan_test_case
from hiring_agent.evals.evaluation_report import print_summary, write_report
from hiring_agent.evals.tool_call_utils import ToolCallRecorder, clean_tool_calls
from hiring_agent.app.clients import agent_params
from hiring_agent.app.agent import build_agent, run_agent
from hiring_agent.app.prompts import EXECUTOR_PROMPT_NAME, PLANNER_PROMPT_NAME, RESPONDER_PROMPT_NAME, load_prompt
from hiring_agent.app.workspace import ROOT_DIR, reset_workspace, workspace_snapshot

GOLDENS_PATH = ROOT_DIR / "goldens" / "goldens.json"


def load_goldens(only: list[int] | None):
    golden_collection = EvaluationDataset()
    golden_collection.add_goldens_from_json_file(str(GOLDENS_PATH))
    selected_goldens = golden_collection.goldens
    if only:
        selected_goldens = [selected_goldens[n - 1] for n in only]
    return EvaluationDataset(goldens=selected_goldens)


def run_metadata() -> dict:
    prompt_summary = ", ".join(
        f"{prompt_name.split('_')[2]} v{load_prompt(prompt_name).version}"
        for prompt_name in (PLANNER_PROMPT_NAME, EXECUTOR_PROMPT_NAME, RESPONDER_PROMPT_NAME)
    )
    return {
        "Planner model": agent_params.planner_model,
        "Executor model": agent_params.executor_model,
        "Responder model": agent_params.responder_model,
        "Judge model": JUDGE_MODEL,
        "Langfuse prompts": prompt_summary,
    }


def run_eval(only: list[int] | None = None) -> tuple[list, str | None]:
    """Run the agent and every metric on the goldens, write the report.

    Returns (rows, report markdown path). The experiment pipeline calls this too.
    """
    golden_dataset = load_goldens(only)
    evaluation_agent = build_agent()
    run_info = run_metadata()

    evaluation_rows = []
    report_path = None
    try:
        for golden in golden_dataset.evals_iterator(
            async_config=AsyncConfig(run_async=False, max_concurrent=1),
            display_config=DisplayConfig(inspect_after_run=False),
        ):
            reset_workspace()
            planner_snapshot = workspace_snapshot()


            trace_metrics = make_trace_metrics()
            plan_judge = make_plan_quality_judge()
            adherence_judge = make_plan_adherence_judge()
            tool_correctness = make_tool_correctness()
            metrics = {**trace_metrics, PLAN_QUALITY_JUDGE: plan_judge, ADHERENCE_JUDGE: adherence_judge,
                       TOOL_CORRECTNESS: tool_correctness}

            recorder = ToolCallRecorder()
            agent_state = run_agent(
                evaluation_agent,
                golden.input,
                callbacks=[CallbackHandler(metrics=list(trace_metrics.values())), recorder],
                full=True,
            )
            evaluation_rows.append((golden, metrics, agent_state))


            tools_test_case = LLMTestCase(
                input=golden.input,
                actual_output=agent_state["response"],
                tools_called=recorder.tool_calls,
                expected_tools=clean_tool_calls(golden.expected_tools),
            )
            for judge, test_case in (
                (plan_judge, plan_test_case(golden.input, agent_state["plan"], planner_snapshot)),
                (adherence_judge, adherence_test_case(golden.input, agent_state["plan"], agent_state["past_steps"])),
                (tool_correctness, tools_test_case),
            ):
                try:
                    judge.measure(test_case)
                except Exception as e:
                    judge.error = f"{type(e).__name__}: {e}"
    finally:

        if evaluation_rows:
            print_summary(evaluation_rows)
            report_path = write_report(evaluation_rows, "agent_eval", run_info)
    print("\nEvaluation report:", report_path)
    return evaluation_rows, report_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", type=int, nargs="+", help="run only these golden numbers (1-based)")
    args = parser.parse_args()

    run_eval(args.only)
