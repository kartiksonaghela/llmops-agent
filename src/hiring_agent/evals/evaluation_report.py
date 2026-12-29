"""Write Markdown and CSV reports for an evaluation run."""

import csv
from datetime import datetime

from hiring_agent.evals.metrics import REPORTS_DIR, THRESHOLD

NO_PLAN_WARNING = "no plans to evaluate"


def _extract_result(metric) -> dict:
    """Score, pass flag and reason of one metric, or the error if it did not run."""
    error = getattr(metric, "error", None)
    score = getattr(metric, "score", None)
    if error or score is None:
        return {"score": None, "passed": False, "reason": f"ERROR: {error or 'no score'}"}
    return {"score": score, "passed": score >= THRESHOLD, "reason": (metric.reason or "").strip()}


def _format_cell(result: dict) -> str:
    return "ERROR" if result["score"] is None else f"{result['score']:.2f} {'PASS' if result['passed'] else 'FAIL'}"


def _single_line(text: str) -> str:
    return " ".join(text.split()).replace("|", "/")


def print_summary(rows) -> None:
    """Print every metric (DeepEval's and our custom judges) for every golden to the terminal.

    DeepEval's own table at the end of a run only knows the trace metrics, so this
    is where Plan Quality and Plan Adherence become visible without opening the report.
    """
    print("\n" + "=" * 80 + "\nEVALUATION METRICS\n" + "=" * 80)
    for i, (golden, metrics, _) in enumerate(rows, 1):
        print(f"\n[{i}] {golden.input}")
        for metric_name, metric in metrics.items():
            metric_result = _extract_result(metric)
            print(f"  {metric_name:<32} {_format_cell(metric_result)}")
            print(f"      {_single_line(metric_result['reason'])}")


def _calculate_averages(results) -> dict[str, float]:
    """Average score per metric over the goldens that got a score (errors are skipped)."""
    averages = {}
    for metric_name in results[0][1]:
        scored = [result[metric_name]["score"] for _, result, _ in results if result[metric_name]["score"] is not None]
        averages[metric_name] = sum(scored) / len(scored) if scored else float("nan")
    return averages


def metric_averages(rows) -> dict[str, float]:
    """Average score per metric for a run: the same numbers as the report's Aggregate table."""
    results = [(golden, {metric_name: _extract_result(metric) for metric_name, metric in metrics.items()}, state) for golden, metrics, state in rows]
    return _calculate_averages(results)


def write_report(rows, name: str, meta: dict) -> str:
    """Write the md + csv report and return the markdown path."""
    results = [(golden, {metric_name: _extract_result(metric) for metric_name, metric in metrics.items()}, state) for golden, metrics, state in rows]
    metric_names = list(results[0][1])
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)


    md = [f"# Agent Eval report - {datetime.now():%d %b %Y, %H:%M}", ""]
    md += [f"- **{k}:** {v}" for k, v in meta.items()]
    md += [f"- **Goldens:** {len(results)}", f"- **Pass threshold:** {THRESHOLD}", ""]

    md += ["## Aggregate", "", "| Metric | Average score | Passed |", "|---|---|---|"]
    averages = _calculate_averages(results)
    for m in metric_names:
        passed = sum(r[m]["passed"] for _, r, _ in results)
        md.append(f"| {m} | {averages[m]:.2f} | {passed}/{len(results)} |")

    md += ["", "### Pass rate by difficulty", "", "| Difficulty | " + " | ".join(metric_names) + " |",
           "|---|" + "---|" * len(metric_names)]
    for level in ("easy", "medium", "difficult"):
        group = [r for g, r, _ in results if (g.additional_metadata or {}).get("difficulty") == level]
        if group:
            md.append(f"| {level} ({len(group)}) | " + " | ".join(f"{sum(r[m]['passed'] for r in group)}/{len(group)}" for m in metric_names) + " |")

    warnings = [(i, m) for i, (_, r, _) in enumerate(results, 1) for m in metric_names if NO_PLAN_WARNING in r[m]["reason"].lower()]
    if warnings:
        md += ["", "## Warnings", ""]
        md += [f"- Golden {i}, {m}: the judge found no plan in the trace, so this score checked nothing." for i, m in warnings]

    md += ["", "## Results per golden", "", "| # | Difficulty | Task | " + " | ".join(metric_names) + " |",
           "|---|---|---|" + "---|" * len(metric_names)]
    for i, (g, r, _) in enumerate(results, 1):
        diff = (g.additional_metadata or {}).get("difficulty", "")
        md.append(f"| {i} | {diff} | {_single_line(g.input)} | " + " | ".join(_format_cell(r[m]) for m in metric_names) + " |")

    md += ["", "## Details", ""]
    for i, (g, r, state) in enumerate(results, 1):
        md += [f"### {i}. {g.input}", "", f"*Difficulty: {(g.additional_metadata or {}).get('difficulty', '')}*", ""]
        if state:
            md += ["**Plan:**", ""] + [f"{n}. {s}" for n, s in enumerate(state["plan"], 1)]
            md += ["", f"**Agent response:** {_single_line(state['response'])}", ""]
        for m in metric_names:
            md += [f"**{m}: {_format_cell(r[m])}**", "", f"- Reason: {_single_line(r[m]['reason'])}", ""]

    md_path = REPORTS_DIR / f"{name}_{stamp}.md"
    md_path.write_text("\n".join(md), encoding="utf-8")


    header = ["#", "difficulty", "type", "task"] + [f"{m} {col}" for m in metric_names for col in ("score", "passed", "reason")]
    with open(md_path.with_suffix(".csv"), "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        for i, (g, r, _) in enumerate(results, 1):
            meta_g = g.additional_metadata or {}
            row = [i, meta_g.get("difficulty", ""), meta_g.get("type", ""), g.input]
            for m in metric_names:
                row += [r[m]["score"], r[m]["passed"], _single_line(r[m]["reason"])]
            writer.writerow(row)
    return str(md_path)
