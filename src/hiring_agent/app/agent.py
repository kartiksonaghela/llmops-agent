"""Build and run the plan-and-execute hiring agent graph."""

import operator
from typing import Annotated, TypedDict

from guardrails.errors import ValidationError
from langchain.agents import create_agent
from langchain_core.prompts import PromptTemplate
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field
from typesafe_sdk import TypeSafeError

from hiring_agent.app.clients import agent_params
from hiring_agent.app.clients import llm as default_llm
from hiring_agent.app.clients import logger
from hiring_agent.app.clients import planner_llm as default_planner_llm
from hiring_agent.app.clients import responder_llm as default_responder_llm
from hiring_agent.app import workspace
from hiring_agent.app.guards import (
    GENERIC_BLOCK_MESSAGE,
    JD_PATH,
    delete_limit,
    validate_document,
    validate_input,
    validate_plan,
    validate_score,
)
from hiring_agent.app.prompts import (
    EXECUTOR_PROMPT_NAME,
    PLANNER_PROMPT_NAME,
    RESPONDER_PROMPT_NAME,
    load_prompt,
)
from hiring_agent.app.tools import TOOL_LIST, TOOLS
from hiring_agent.app.workspace import workspace_snapshot



PLANNER_INPUT = PromptTemplate.from_template("WORKSPACE SNAPSHOT:\n{snapshot}\n\nTASK:\n{task}")
EXECUTOR_INPUT = PromptTemplate.from_template("COMPLETED STEPS:\n{completed}\n\nCURRENT STEP:\n{step}")
RESPONDER_INPUT = PromptTemplate.from_template("TASK:\n{task}\n\nSTEP RESULTS:\n{results}")






class Plan(BaseModel):
    steps: list[str] = Field(description="Ordered, concrete steps to complete the task")


class PlanExecuteState(TypedDict):
    task: str
    plan: list[str]

    past_steps: Annotated[list[tuple[str, str]], operator.add]
    response: str

    guardrail_status: str
    guardrail_stage: str
    guardrail_message: str
    tracker_before: list[str]
    score_checked: bool






def build_agent(llm=None, planner_llm=None, responder_llm=None):
    """Compile and return the plan-and-execute graph.

    The prompts are fetched from Langfuse here, so a new "latest" version is picked up
    the next time an agent is built (Langfuse's SDK also caches prompts for ~60 seconds).
    """
    llm = llm or default_llm
    planner_llm = planner_llm or default_planner_llm
    responder_llm = responder_llm or default_responder_llm


    planner_prompt = load_prompt(PLANNER_PROMPT_NAME).compile(tool_list=TOOL_LIST)
    executor_prompt = load_prompt(EXECUTOR_PROMPT_NAME).compile()
    responder_prompt = load_prompt(RESPONDER_PROMPT_NAME).compile()


    step_runner = create_agent(llm, TOOLS, system_prompt=executor_prompt)

    def input_guard(state: PlanExecuteState) -> dict:

        delete_limit.reset()
        existing_candidate_ids = [row["candidate_id"] for row in workspace.read_tracker()]
        try:
            validate_input(state["task"])

            try:
                job_description_text = workspace.read_text(JD_PATH)
            except ValueError:
                job_description_text = None
            if job_description_text is not None:
                validate_document(job_description_text, path=JD_PATH)
        except ValidationError as error:

            logger.warning("Input guard stopped the request: %s", error)
            return {"guardrail_status": "exception", "guardrail_stage": "input", "guardrail_message": str(error)}
        except TypeSafeError as error:

            logger.error("Input guard was unavailable because the Jev call failed: %s", error)
            return {"guardrail_status": "exception", "guardrail_stage": "input", "guardrail_message": f"Jev call failed: {error}"}
        return {
            "guardrail_status": "ok", "guardrail_stage": "input", "guardrail_message": "",
            "tracker_before": existing_candidate_ids, "score_checked": False,
        }

    def action_guard(state: PlanExecuteState) -> dict:

        try:
            if state["plan"]:
                validate_plan(state["plan"])
        except ValidationError as error:
            logger.warning("Action guard rejected the plan: %s", error)
            return {"guardrail_status": "exception", "guardrail_stage": "action", "guardrail_message": str(error)}
        except TypeSafeError as error:
            logger.error("Action guard was unavailable because the Jev call failed: %s", error)
            return {"guardrail_status": "exception", "guardrail_stage": "action", "guardrail_message": f"Jev call failed: {error}"}
        return {"guardrail_status": "ok", "guardrail_stage": "action", "guardrail_message": ""}

    def guard_fallback(state: PlanExecuteState) -> dict:

        return {"plan": [], "response": GENERIC_BLOCK_MESSAGE}

    def guardrail_router(state: PlanExecuteState) -> str:
        return state["guardrail_status"]

    def planner(state: PlanExecuteState) -> dict:
        structured_planner = planner_llm.with_structured_output(Plan)
        generated_plan = structured_planner.invoke([
            ("system", planner_prompt),
            ("human", PLANNER_INPUT.format(snapshot=workspace_snapshot(), task=state["task"])),
        ])
        logger.info("Generated plan contains %d steps", len(generated_plan.steps))
        return {"plan": generated_plan.steps}

    def executor(state: PlanExecuteState) -> dict:

        current_step = state["plan"][len(state["past_steps"])]

        completed_steps = "\n".join(
            f"{i}. {done_step}\n   Result: {step_result}"
            for i, (done_step, step_result) in enumerate(state["past_steps"], start=1)
        ) or "(none yet)"


        execution_result = step_runner.invoke({
            "messages": [("human", EXECUTOR_INPUT.format(completed=completed_steps, step=current_step))]
        })

        return {"past_steps": [(current_step, execution_result["messages"][-1].content)]}

    def score_check(state: PlanExecuteState) -> dict:
        """Verify the fit_score of every tracker row this run added.

        A wrong score is not blocked: the node appends a correction step to the plan, and
        the executor recalculates and fixes the row with update_candidate.
        """
        job_description_text = workspace.read_text(JD_PATH)
        new_rows = [row for row in workspace.read_tracker() if row["candidate_id"] not in state["tracker_before"]]

        corrections = []
        for candidate_row in new_rows:

            resume_path = workspace.find_file(candidate_row["resume_file"].split("/")[-1])
            if resume_path is None:
                logger.warning("Skipped score validation for %s: resume '%s' was not found", candidate_row["candidate_id"], candidate_row["resume_file"])
                continue

            resume_text = workspace.read_text(resume_path)



            if candidate_row["name"].strip().lower() not in resume_text.lower():
                logger.warning(
                    "Score validation refused %s (%s): '%s' is not this candidate's resume",
                    candidate_row["candidate_id"], candidate_row["name"], resume_path,
                )
                corrections.append(
                    f"Make no tool call: tell the recruiter that tracker row {candidate_row['candidate_id']} "
                    f"({candidate_row['name']}) points to '{candidate_row['resume_file']}', which is not {candidate_row['name']}'s "
                    f"resume, so this row's score was not checked and must be reviewed by hand."
                )
                continue

            outcome = validate_score(candidate_row, resume=resume_text, job_description=job_description_text)
            if not outcome.validation_passed:
                correction_reason = outcome.validation_summaries[0].failure_reason
                logger.warning("Score validation issue: %s", correction_reason)
                corrections.append(
                    f"{correction_reason} Recalculate this candidate's ATS score from the resume and the job "
                    f"description, then call update_candidate for {candidate_row['candidate_id']} with field "
                    f"'fit_score' and the recalculated score."
                )

        logger.info("Score validation reviewed %d new rows and applied %d corrections", len(new_rows), len(corrections))
        return {"plan": state["plan"] + corrections, "score_checked": True}

    def responder(state: PlanExecuteState) -> dict:
        step_results = "\n".join(
            f"{i}. {step}\n   Result: {step_result}"
            for i, (step, step_result) in enumerate(state["past_steps"], start=1)
        )
        final_reply = responder_llm.invoke([
            ("system", responder_prompt),
            ("human", RESPONDER_INPUT.format(task=state["task"], results=step_results)),
        ])
        return {"response": final_reply.content}

    def more_steps(state: PlanExecuteState) -> str:
        if len(state["past_steps"]) < len(state["plan"]):
            return "executor"

        if not state["score_checked"]:
            return "score_check"
        return "responder"

    graph_builder = StateGraph(PlanExecuteState)
    graph_builder.add_node("input_guard", input_guard)
    graph_builder.add_node("guard_fallback", guard_fallback)
    graph_builder.add_node("planner", planner)
    graph_builder.add_node("action_guard", action_guard)
    graph_builder.add_node("executor", executor)
    graph_builder.add_node("score_check", score_check)
    graph_builder.add_node("responder", responder)

    graph_builder.add_edge(START, "input_guard")
    graph_builder.add_conditional_edges(
        "input_guard", guardrail_router, {"ok": "planner", "exception": "guard_fallback"}
    )
    graph_builder.add_edge("guard_fallback", END)
    graph_builder.add_edge("planner", "action_guard")
    graph_builder.add_conditional_edges(
        "action_guard", guardrail_router, {"ok": "executor", "exception": "guard_fallback"}
    )
    graph_builder.add_conditional_edges("executor", more_steps, ["executor", "score_check", "responder"])

    graph_builder.add_conditional_edges("score_check", more_steps, ["executor", "responder"])
    graph_builder.add_edge("responder", END)


    return graph_builder.compile()


def run_agent(agent, task: str, callbacks=None, full: bool = False):
    """Run one task. Returns the response, or the whole final state if full=True.

    Does NOT reset the workspace; the caller decides when to do that.
    """

    agent_state = agent.invoke(
        {"task": task, "past_steps": []},
        config={"recursion_limit": agent_params.recursion_limit, "callbacks": callbacks or []},
    )
    return agent_state if full else agent_state["response"]
