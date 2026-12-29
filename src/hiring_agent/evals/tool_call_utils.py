"""Normalize recorded tool calls for exact evaluation comparison."""

from deepeval.test_case import ToolCall
from langchain_core.callbacks import BaseCallbackHandler

FREE_TEXT_ARGS = {"notes", "subject", "body"}


def _is_lookup_call(tool_name: str, tool_args: dict) -> bool:
    return tool_name == "list_files" or (tool_name == "read_file" and tool_args.get("path") == "candidates.csv")


def clean_tool_call(name: str, args: dict) -> ToolCall | None:
    """The call as ToolCorrectness should see it, or None if it is a lookup read."""
    normalized_args = args or {}
    if _is_lookup_call(name, normalized_args):
        return None

    stable_args = {key: value for key, value in normalized_args.items() if key not in FREE_TEXT_ARGS}
    if "nice_to_haves" in stable_args:
        matched_skills = [skill.strip() for skill in str(stable_args["nice_to_haves"]).split(";") if skill.strip()]
        stable_args["nice_to_haves"] = ";".join(sorted(matched_skills))
    return ToolCall(name=name, input_parameters=stable_args)


def clean_tool_calls(calls: list[ToolCall]) -> list[ToolCall]:
    """Clean a list of ToolCalls, e.g. a golden's expected_tools."""
    cleaned_calls = [clean_tool_call(call.name, call.input_parameters) for call in calls or []]
    return [call for call in cleaned_calls if call is not None]


class ToolCallRecorder(BaseCallbackHandler):
    """LangChain callback: collects every tool call of one run, in order, already cleaned.

    Pass it next to DeepEval's CallbackHandler: run_agent(..., callbacks=[..., recorder]).
    LangChain hands callbacks down to the executor's sub-agent, so its tool calls are
    seen too. Use a NEW recorder for every golden.
    """

    def __init__(self):
        self.tool_calls: list[ToolCall] = []

    def on_tool_start(self, serialized, input_str, *, inputs=None, **kwargs):
        cleaned_call = clean_tool_call(serialized["name"], inputs)
        if cleaned_call is not None:
            self.tool_calls.append(cleaned_call)
