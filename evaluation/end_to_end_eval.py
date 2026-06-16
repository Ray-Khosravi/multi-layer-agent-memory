"""
End-to-end evaluation runner (Instructions section 23.6, Phase 19).

Runs every evaluation, aggregates the results, and writes a JSON report plus a
human-readable Markdown summary to evaluation/results/.

Run directly:  uv run python -m evaluation.end_to_end_eval
"""

import asyncio
import json
from pathlib import Path
from typing import Any

from evaluation.isolation_eval import run_isolation_eval
from evaluation.memory_retrieval_eval import run_retrieval_eval
from evaluation.memory_write_eval import run_write_eval
from evaluation.personalization_eval import run_personalization_eval

RESULTS_DIR = Path(__file__).parent / "results"


async def run_all() -> dict[str, Any]:
    retrieval = await run_retrieval_eval()
    write = run_write_eval()
    personalization = await run_personalization_eval()
    isolation = await run_isolation_eval()
    evaluations = [retrieval, write, personalization, isolation]
    return {
        "evaluations": evaluations,
        "all_passed": all(e["passed"] for e in evaluations),
    }


def _to_markdown(report: dict[str, Any]) -> str:
    lines = ["# Evaluation Report", ""]
    lines.append(f"**All passed:** {report['all_passed']}")
    lines.append("")
    lines.append("| Evaluation | Passed | Key metric |")
    lines.append("|------------|--------|-----------|")
    key_metric = {
        "retrieval": lambda e: f"recall@{e['k']}={e['recall_at_k']:.2f}",
        "memory_write": lambda e: f"accuracy={e['accuracy']:.2f}",
        "personalization": lambda e: f"improvement={e['improvement']:.2f}",
        "isolation": lambda e: f"failures={e['isolation_failures']}",
    }
    for evaluation in report["evaluations"]:
        name = evaluation["name"]
        metric = key_metric.get(name, lambda _e: "")(evaluation)
        lines.append(f"| {name} | {'✅' if evaluation['passed'] else '❌'} | {metric} |")
    return "\n".join(lines) + "\n"


def write_reports(report: dict[str, Any], out_dir: Path = RESULTS_DIR) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "eval_report.json"
    md_path = out_dir / "eval_report.md"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    md_path.write_text(_to_markdown(report), encoding="utf-8")
    return json_path, md_path


async def main() -> None:
    report = await run_all()
    json_path, md_path = write_reports(report)
    print(f"Wrote {json_path}")
    print(f"Wrote {md_path}")
    print(f"All passed: {report['all_passed']}")


if __name__ == "__main__":
    asyncio.run(main())
