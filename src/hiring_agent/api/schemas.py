"""Define the HTTP request and response models."""

from typing import Literal

from pydantic import BaseModel, Field, computed_field


class TaskRequest(BaseModel):
    task: str = Field(min_length=1, description="One plain-English hiring task")


class Changes(BaseModel):
    """What one agent run did to the workspace (before/after snapshot diff)."""
    added: list[str]
    moved: list[tuple[str, str]]
    deleted: list[str]
    new_rows: int


class AgentRunResponse(BaseModel):
    """The public part of the agent's final state, plus the workspace changes.

    guardrail_message (the real reason a guard blocked), tracker_before and score_checked
    are left out on purpose: the block reason stays in the server log so an attacker
    can't learn which check fired, and the other two are internal bookkeeping.
    """
    task: str
    plan: list[str]
    past_steps: list[tuple[str, str]]
    response: str

    guardrail_status: str | None = None
    guardrail_stage: str | None = None
    changes: Changes






class WorkspaceResponse(BaseModel):
    tree: dict[str, list[str]]
    tracker: list[dict[str, str]]
    has_job_description: bool
    upload_types: list[str]



class FileContentResponse(BaseModel):
    path: str
    content: str


class UploadResponse(BaseModel):
    saved: list[str]
    errors: list[str]






class HealthResponse(BaseModel):
    openai: Literal["healthy", "unhealthy"]
    openai_error: str | None = None
    jev: Literal["healthy", "unhealthy"]
    jev_error: str | None = None


    @computed_field
    @property
    def status(self) -> Literal["healthy", "unhealthy"]:
        if self.openai == "healthy" and self.jev == "healthy":
            return "healthy"
        return "unhealthy"
