"""Remove the challenger stage tag from the current MLflow run."""

from hiring_agent.utils.mlflow_utils import CHALLENGER, get_run_by_stage, init_mlflow, reject_challenger

experiment_id = init_mlflow()

challenger_run = get_run_by_stage(CHALLENGER, experiment_id)
print(f"Challenger selected for rejection: {challenger_run.info.run_id}  ({challenger_run.info.run_name})")

reject_challenger(experiment_id)
print(f"Removed the stage label from {challenger_run.info.run_id}")
