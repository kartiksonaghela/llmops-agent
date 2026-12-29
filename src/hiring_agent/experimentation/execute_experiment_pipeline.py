"""Run an evaluation experiment and log it as an MLflow challenger."""

import argparse
import re
import time
from pathlib import Path

import mlflow

from hiring_agent.config.parameter_config import PARAMS_PATH, ROOT_DIR, params_config
from hiring_agent.app.prompts import (
    EXECUTOR_PROMPT_NAME,
    PLANNER_PROMPT_NAME,
    RESPONDER_PROMPT_NAME,
    load_prompt,
)
from hiring_agent.evals.eval_agent import GOLDENS_PATH, run_eval
from hiring_agent.evals.metrics import JUDGE_MODEL, TRACES_DIR
from hiring_agent.evals.evaluation_report import metric_averages
from hiring_agent.utils.mlflow_utils import CHALLENGER, TRACKING_URI, demote_stale_challengers, init_mlflow, set_stage


CODE_DIRS = ["app", "config", "evals"]


def flatten_params(params_dict: dict) -> dict:
    """Flatten the nested params into one level: {"agent": {"k": v}} -> {"k": v}."""
    flattened = {}
    for key, value in params_dict.items():
        nested_items = flatten_params(value).items() if isinstance(value, dict) else [(key, value)]
        for flat_key, flat_value in nested_items:

            if flat_key in flattened:
                raise ValueError(f"Duplicate key found: {flat_key}")
            flattened[flat_key] = flat_value
    return flattened


def metric_key(name: str) -> str:
    """MLflow rejects '(' and ')' in metric names: "Plan Quality (sees workspace)" -> "plan_quality_sees_workspace"."""
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def prompt_versions_and_texts() -> tuple[dict, dict]:
    """The Langfuse version and the raw text of each system prompt the agent uses.

    A prompt that could not be fetched (local fallback) is logged as version "fallback",
    so a run that did not use the Langfuse prompts is easy to spot.
    """
    prompt_versions, prompt_texts = {}, {}
    for prompt_name in (PLANNER_PROMPT_NAME, EXECUTOR_PROMPT_NAME, RESPONDER_PROMPT_NAME):
        loaded_prompt = load_prompt(prompt_name)
        role = prompt_name.split("_")[2]
        prompt_versions[f"{role}_prompt_version"] = "fallback" if loaded_prompt.is_fallback else loaded_prompt.version
        prompt_texts[prompt_name] = loaded_prompt.prompt
    return prompt_versions, prompt_texts


def return_code_files() -> list[Path]:
    """Every .py file of the agent, its config and the evals, plus params.yaml."""
    package_dir = ROOT_DIR / "src" / "hiring_agent"
    code_files = [path for folder in CODE_DIRS for path in sorted((package_dir / folder).glob("*.py"))]
    return code_files + [PARAMS_PATH]


def code_artifact_dir(code_file: Path) -> str:
    """Artifact folder of a code file: src/hiring_agent/app/agent.py -> code/src/hiring_agent/app."""
    return (Path("code") / code_file.parent.relative_to(ROOT_DIR)).as_posix()


def get_run_traces(since: float) -> list[Path]:
    """Trace files written during this run.

    Trace filenames have no timestamp (a new run overwrites the old file for the same
    task), so the files modified after the run started are exactly this run's traces.
    """
    return sorted(path for path in TRACES_DIR.glob("*.json") if path.stat().st_mtime >= since)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", type=int, nargs="+", help="run only these golden numbers (1-based)")
    cli_args = parser.parse_args()

    experiment_id = init_mlflow()


    stale_count = demote_stale_challengers(experiment_id)
    if stale_count:
        print(f"Removed the {CHALLENGER} label from {stale_count} leftover run(s)")

    with mlflow.start_run() as run:
        set_stage(run.info.run_id, CHALLENGER)


        prompt_versions, prompt_texts = prompt_versions_and_texts()
        params_dict = flatten_params(params_config.model_dump())
        mlflow.log_params({**params_dict, **prompt_versions, "judge_model": JUDGE_MODEL})


        start = time.time()
        evaluation_rows, report_path = run_eval(cli_args.only)


        metrics = {metric_key(name): round(avg, 2) for name, avg in metric_averages(evaluation_rows).items()}
        mlflow.log_metrics(metrics)


        mlflow.log_artifact(GOLDENS_PATH, "golden_dataset")
        mlflow.log_artifact(report_path, "reports")
        mlflow.log_artifact(Path(report_path).with_suffix(".csv"), "reports")
        for trace_file in get_run_traces(since=start):
            mlflow.log_artifact(trace_file, "traces")
        for prompt_name, prompt_text in prompt_texts.items():
            mlflow.log_text(prompt_text, artifact_file=f"prompts/{prompt_name}.txt")
        for code_file in return_code_files():

            mlflow.log_artifact(code_file, code_artifact_dir(code_file))

    print(f"\nMLflow run: {run.info.run_name} ({run.info.run_id})")
    print(f"{TRACKING_URI}/#/experiments/{run.info.experiment_id}/runs/{run.info.run_id}")
