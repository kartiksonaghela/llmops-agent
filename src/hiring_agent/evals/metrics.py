"""Metric factories used by the agent evaluation."""

import os

from deepeval.models import OpenAIModel
from deepeval.metrics import TaskCompletionMetric, ToolCorrectnessMetric
from deepeval.test_case import ToolCallParams
from dotenv import load_dotenv

from hiring_agent.app.workspace import ROOT_DIR
from hiring_agent.evals.adherence_judge import make_adherence_judge
from hiring_agent.evals.plan_judge import make_plan_judge
from hiring_agent.evals.trace_cleanup import with_slim_trace

load_dotenv()

JUDGE_MODEL = "gpt-5.4-mini"
THRESHOLD = 0.7

RESULTS_DIR = ROOT_DIR / "eval_results"
TRACES_DIR = RESULTS_DIR / "traces"
REPORTS_DIR = RESULTS_DIR / "reports"

SlimTaskCompletion = with_slim_trace(TaskCompletionMetric, save_dir=TRACES_DIR)

PLAN_QUALITY_JUDGE = "Plan Quality (sees workspace)"
ADHERENCE_JUDGE = "Plan Adherence (custom)"
TOOL_CORRECTNESS = "Tool Correctness"


def make_judge_model() -> OpenAIModel:
    api_key = os.getenv("AICREDITS_API_KEY") or os.getenv("OPENAI_API_KEY")
    base_url = os.getenv("AICREDITS_BASE_URL") or os.getenv("OPENAI_BASE_URL")
    if not api_key:
        raise RuntimeError("AICREDITS_API_KEY or OPENAI_API_KEY must be set for DeepEval judges")
    return OpenAIModel(model=JUDGE_MODEL, api_key=api_key, base_url=base_url, temperature=0)


def make_trace_metrics() -> dict:
    """Metrics that read the trace. They are attached to the CallbackHandler."""
    return {
        "Task Completion": SlimTaskCompletion(
            threshold=THRESHOLD,
            model=make_judge_model(),
            async_mode=False,
        ),
    }


def make_plan_quality_judge():
    """Our Plan Quality judge. It does not read the trace; eval_agent.py calls it directly."""
    return make_plan_judge(model=make_judge_model(), threshold=THRESHOLD)


def make_plan_adherence_judge():
    """Our Plan Adherence judge. It reads the plan and the executor's step results, not the trace."""
    return make_adherence_judge(model=make_judge_model(), threshold=THRESHOLD)


def make_tool_correctness():
    """DeepEval's Tool Correctness: the agent's tool calls vs the golden's expected_tools.

    Exact match, decided in code with no LLM: same tools, same order, same arguments
    -> 1, anything else -> 0. should_exact_match compares call by call, so the order is
    checked too.

    No available_tools are passed, so DeepEval skips its LLM tool-selection check. That
    check read our cleaned calls (no subject/body) and marked correct drafts down, and
    it made a deterministic metric noisy.
    """
    return ToolCorrectnessMetric(
        should_exact_match=True,
        evaluation_params=[ToolCallParams.INPUT_PARAMETERS],
        threshold=THRESHOLD,
        async_mode=False,
    )
