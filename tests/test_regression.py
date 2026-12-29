"""Regression gate for challenger metrics."""

import json
from pathlib import Path

import pytest

from hiring_agent.utils.compute_noise_thresholds import THRESHOLDS_PATH
from hiring_agent.utils.mlflow_utils import CHALLENGER, CHAMPION, get_metrics_from_stage, init_mlflow

MULTIPLIER = 2


def load_thresholds(thresholds_path: Path) -> dict:
    with open(thresholds_path, "r") as file:
        return json.load(file)["noise_thresholds"]


tracking_experiment_id = init_mlflow()

challenger_metrics = get_metrics_from_stage(CHALLENGER, tracking_experiment_id)
champion_metrics = get_metrics_from_stage(CHAMPION, tracking_experiment_id)
noise_thresholds = load_thresholds(THRESHOLDS_PATH)

champion_metrics_names = sorted(champion_metrics)
challenger_metrics_names = sorted(challenger_metrics)


def test_similar_metric_names():
    if champion_metrics_names != challenger_metrics_names:
        pytest.exit(reason=f"Comparison metrics are different: champion {champion_metrics_names}, "
                           f"challenger {challenger_metrics_names}")


@pytest.mark.parametrize(argnames="metric", argvalues=challenger_metrics_names)
def test_regression_on_metrics(metric: str):
    if metric not in noise_thresholds:
        pytest.fail(f"No noise threshold for metric {metric!r}; thresholds.json and the eval metrics are out of sync")

    noise_threshold = MULTIPLIER * noise_thresholds[metric]
    champion_value = champion_metrics[metric]
    challenger_value = challenger_metrics[metric]

    lower_bound = champion_value - noise_threshold
    assert challenger_value >= lower_bound, (
        f"Metric {metric!r} regressed: challenger={challenger_value:.4f} < "
        f"champion={champion_value:.4f} - {MULTIPLIER} * noise = {lower_bound:.4f}"
    )
