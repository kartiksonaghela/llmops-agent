"""Expose the agent execution endpoint."""

from fastapi import APIRouter, HTTPException, status
from langfuse import get_client, propagate_attributes
from langfuse.langchain import CallbackHandler

from hiring_agent.api.schemas import AgentRunResponse, Changes, TaskRequest
from hiring_agent.app import workspace
from hiring_agent.app.agent import build_agent, run_agent
from hiring_agent.app.clients import logger

router = APIRouter(prefix="/agent", tags=["agent"])
agent = build_agent()

langfuse = get_client()
langfuse_handler = CallbackHandler()

TRACE_NAME = "hiring-agent-run"






def take_snapshot() -> dict:
    """Every file path and every tracker id, taken before and after a run."""
    file_paths = {path for paths in workspace.file_tree().values() for path in paths}
    candidate_ids = {row["candidate_id"] for row in workspace.read_tracker()}
    return {"files": file_paths, "tracker_ids": candidate_ids}


def diff_snapshots(before: dict, after: dict) -> Changes:
    """Added, moved and deleted files plus new tracker rows."""
    added_files = sorted(after["files"] - before["files"])
    deleted_files = sorted(before["files"] - after["files"])


    moved_files = []
    for old in list(deleted_files):
        name = old.split("/")[-1]
        new = next((path for path in added_files if path.split("/")[-1] == name), None)
        if new:
            moved_files.append((old, new))
            deleted_files.remove(old)
            added_files.remove(new)

    new_rows = len(after["tracker_ids"] - before["tracker_ids"])
    return Changes(added=added_files, moved=moved_files, deleted=deleted_files, new_rows=new_rows)


@router.post("/run", response_model=AgentRunResponse)
def run(request: TaskRequest) -> AgentRunResponse:
    snapshot_before = take_snapshot()

    with langfuse.start_as_current_observation(
        as_type="span",
        name=TRACE_NAME,
        input=request.task,
    ) as root_span:
        with propagate_attributes(trace_name=TRACE_NAME):
            try:
                state = run_agent(agent, request.task, callbacks=[langfuse_handler], full=True)
            except Exception as exc:
                logger.error(f"[agent] request failed: {type(exc).__name__}: {exc}")
                root_span.update(level="ERROR", status_message=str(exc))
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Failed to run the agent.",
                ) from exc
        root_span.update(output=state["response"])



    return AgentRunResponse(**state, changes=diff_snapshots(snapshot_before, take_snapshot()))
