import os
from logging import Formatter, INFO, StreamHandler, getLogger

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

from hiring_agent.config.parameter_config import params_config

load_dotenv()

agent_params = params_config.agent

model_client_options = {}
provider_api_key = os.getenv("AICREDITS_API_KEY") or os.getenv("OPENAI_API_KEY")
provider_base_url = os.getenv("AICREDITS_BASE_URL") or os.getenv("OPENAI_BASE_URL")
if provider_api_key:
    model_client_options["api_key"] = provider_api_key
if provider_base_url:
    model_client_options["base_url"] = provider_base_url

logger = getLogger(name="Hiring Agent")
log_handler = StreamHandler()
logger.addHandler(log_handler)
logger.setLevel(INFO)
logger.propagate = False
log_handler.setFormatter(Formatter(fmt="%(asctime)s - %(name)s - %(levelname)s - %(message)s"))





planner_llm = ChatOpenAI(
    model=agent_params.planner_model,
    reasoning_effort=agent_params.planner_reasoning_effort,
    **model_client_options,
)
llm = ChatOpenAI(
    model=agent_params.executor_model,
    temperature=agent_params.executor_temperature,
    **model_client_options,
)
responder_llm = ChatOpenAI(
    model=agent_params.responder_model,
    temperature=agent_params.responder_temperature,
    **model_client_options,
)
