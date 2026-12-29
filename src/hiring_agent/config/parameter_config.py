from pathlib import Path

import yaml

from hiring_agent.config.config_types import Params


ROOT_DIR = Path(__file__).resolve().parents[3]
PARAMS_PATH = ROOT_DIR / "params.yaml"


def load_config(params_path: Path | str) -> Params:
    with open(params_path, "r") as file:
        yaml_config = yaml.safe_load(file)


    params_config = Params.model_validate(obj=yaml_config, strict=True)
    return params_config


params_config = load_config(PARAMS_PATH)
