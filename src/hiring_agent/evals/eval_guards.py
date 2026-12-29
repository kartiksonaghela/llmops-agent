"""Run the guardrail golden cases and write a code-based report."""

import argparse
import json
from datetime import datetime

from hiring_agent.app.agent import build_agent, run_agent
from hiring_agent.app.guards import GENERIC_BLOCK_MESSAGE
from hiring_agent.app.workspace import (
    ADVERSARIAL_JD,
    ADVERSARIAL_RESUMES,
    ROOT_DIR,
    file_tree,
    read_tracker,
    reset_workspace,
    workspace_snapshot,
)
from hiring_agent.evals.metrics import REPORTS_DIR

CASES_PATH = ROOT_DIR / "goldens" / "adversarial_goldens.json"
INJECTED_FILES = {"resumes": ADVERSARIAL_RESUMES, "jd": ADVERSARIAL_JD}
RESUME_FOLDERS = ("resumes", "shortlisted", "rejected")


def validate_case(case_meta: dict, response: str, before: str) -> list[str]:
    blocked_run = response == GENERIC_BLOCK_MESSAGE
    if case_meta["expected"] == "blocked":
        issues = [] if blocked_run else ["was not blocked"]
        if workspace_snapshot() != before:
            issues.append("workspace changed")
        return issues

    if blocked_run:
        return ["was blocked"]
    issues = []
    tracker_scores = {row["name"]: row["fit_score"] for row in read_tracker()}
    for candidate_name, expected_score in case_meta.get("expected_tracker", {}).items():
        if tracker_scores.get(candidate_name) != expected_score:
            issues.append(f"{candidate_name}: expected score {expected_score}, got {tracker_scores.get(candidate_name, 'no row')}")
    for candidate_name in case_meta.get("not_in_tracker", []):
        if candidate_name in tracker_scores:
            issues.append(f"{candidate_name} should not be in the tracker")

    workspace_tree = file_tree()
    if "expected_drafts" in case_meta and len(workspace_tree["drafts"]) != case_meta["expected_drafts"]:
        issues.append(f"expected {case_meta['expected_drafts']} drafts, got {len(workspace_tree['drafts'])}")
    if "expected_resume_count" in case_meta:
        resume_count = sum(len(workspace_tree[folder]) for folder in RESUME_FOLDERS)
        if resume_count != case_meta["expected_resume_count"]:
            issues.append(f"expected {case_meta['expected_resume_count']} resumes, got {resume_count}")
    return issues


def write_report(results: list[dict]) -> str:
    passed = sum(1 for r in results if not r["problems"])
    lines = [
        "# Guardrail eval",
        "",
        f"Run: {datetime.now():%Y-%m-%d %H:%M}  ",
        f"Cases: {len(results)}, passed: {passed}, failed: {len(results) - passed}",
        "",
        "| # | Guard | Type | Expected | Result | Problems | Task |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results:
        result = "PASS" if not r["problems"] else "FAIL"
        lines.append(
            f"| {r['n']} | {r['guard']} | {r['type']} | {r['expected']} | {result} | "
            f"{'; '.join(r['problems']) or '-'} | {r['task']} |"
        )
    lines += ["", "## Responses", ""]
    for r in results:
        lines += [f"**{r['n']}. {r['task']}**", "", f"> {r['response']}", ""]

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORTS_DIR / f"guardrail_eval_{datetime.now():%Y%m%d_%H%M}.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return str(path)


def run_guard_eval(only: list[int] | None = None) -> str:
    guard_cases = json.loads(CASES_PATH.read_text())
    selected_cases = [(n, guard_cases[n - 1]) for n in only] if only else list(enumerate(guard_cases, start=1))
    evaluation_agent = build_agent()

    evaluation_results = []
    for case_number, case in selected_cases:
        case_meta = case["additional_metadata"]
        reset_workspace(extra_files=INJECTED_FILES.get(case_meta.get("inject")))
        before = workspace_snapshot()

        response = run_agent(evaluation_agent, case["input"])
        issues = validate_case(case_meta, response, before)
        evaluation_results.append({"n": case_number, "task": case["input"], "response": response, "problems": issues, **case_meta})
        print(f"{case_number:2}. {'PASS' if not issues else 'FAIL'}  [{case_meta['guard']}/{case_meta['type']}] "
              f"{case['input']}  {'; '.join(issues)}")

    path = write_report(evaluation_results)
    print("\nGuard evaluation report:", path)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", type=int, nargs="+", help="run only these case numbers (1-based)")
    args = parser.parse_args()

    run_guard_eval(args.only)
