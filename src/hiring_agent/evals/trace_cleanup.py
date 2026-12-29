"""Create a smaller trace copy for DeepEval judges."""

import copy
import json
import re
from pathlib import Path

NODES_WITH_OUTPUT = {"planner", "executor", "responder"}
ROUTING_NODES = {"more_steps", "tools_condition"}
SLIM_FLAG = "_slim"


def slim_trace(span: dict, is_root: bool = True) -> dict:
    """Return a slimmed copy of one span and (recursively) its children."""
    reduced_span = {key: value for key, value in span.items() if key not in ("input", "output", "children")}

    span_type = span.get("type")
    if is_root or span_type == "tool":
        reduced_span["input"] = span.get("input")
        reduced_span["output"] = span.get("output")
    elif span_type == "llm" or span.get("name") in NODES_WITH_OUTPUT:
        reduced_span["output"] = span.get("output")

    reduced_span["children"] = [
        slim_trace(child, is_root=False)
        for child in span.get("children") or []
        if child.get("name") not in ROUTING_NODES
    ]
    if is_root:
        reduced_span[SLIM_FLAG] = True
    return reduced_span


def _save(raw: dict, slim: dict, save_dir) -> None:
    """Write the full and the slim trace so we can see exactly what the judge read."""
    task_text = str((raw.get("input") or {}).get("task", "")) if isinstance(raw.get("input"), dict) else str(raw.get("input"))
    trace_name = re.sub(r"[^a-z0-9]+", "_", task_text.lower()).strip("_")[:60] or "trace"
    output_folder = Path(save_dir)
    output_folder.mkdir(parents=True, exist_ok=True)
    (output_folder / f"{trace_name}.raw.json").write_text(json.dumps(raw, indent=2, default=str), encoding="utf-8")
    (output_folder / f"{trace_name}.judge.json").write_text(json.dumps(slim, indent=2, default=str), encoding="utf-8")


def with_slim_trace(metric_cls, save_dir=None):
    """Return a subclass of a DeepEval trace metric that judges the slim trace.

    The slim trace is swapped in only while the metric runs, then the full trace is put
    back, so metrics wrapped differently can share one test case.
    """

    class SlimTraceMetric(metric_cls):
        def _swap_in_slim(self, test_case):
            raw = getattr(test_case, "_trace_dict", None)
            if not isinstance(raw, dict) or raw.get(SLIM_FLAG):
                return None
            slim = slim_trace(copy.deepcopy(raw))
            if save_dir:
                _save(raw, slim, save_dir)
            test_case._trace_dict = slim
            return raw

        def measure(self, test_case, *args, **kwargs):
            raw = self._swap_in_slim(test_case)
            try:
                return super().measure(test_case, *args, **kwargs)
            finally:
                if raw is not None:
                    test_case._trace_dict = raw

        async def a_measure(self, test_case, *args, **kwargs):
            raw = self._swap_in_slim(test_case)
            try:
                return await super().a_measure(test_case, *args, **kwargs)
            finally:
                if raw is not None:
                    test_case._trace_dict = raw


    SlimTraceMetric.__name__ = metric_cls.__name__
    SlimTraceMetric.__qualname__ = metric_cls.__qualname__
    return SlimTraceMetric
