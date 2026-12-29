"""Promote the current challenger MLflow run."""

from hiring_agent.utils.mlflow_utils import CHALLENGER, CHAMPION, get_run_by_stage, init_mlflow, promote_challenger

experiment_id = init_mlflow()

champion_run = get_run_by_stage(CHAMPION, experiment_id)
challenger_run = get_run_by_stage(CHALLENGER, experiment_id)

print(f"Champion currently active: {champion_run.info.run_id}  ({champion_run.info.run_name})")
print(f"Challenger under review: {challenger_run.info.run_id}  ({challenger_run.info.run_name})")

old_id, new_id = promote_challenger(experiment_id)
print(f"Archived previous champion: {old_id}")
print(f"Promoted run {new_id} to {CHAMPION}")
