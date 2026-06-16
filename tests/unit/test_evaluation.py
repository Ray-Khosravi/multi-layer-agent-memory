"""Unit tests for the evaluation suite (Phase 19). Deterministic, no infrastructure."""

import pytest

from evaluation.end_to_end_eval import run_all, write_reports
from evaluation.isolation_eval import run_isolation_eval
from evaluation.memory_retrieval_eval import run_retrieval_eval
from evaluation.memory_write_eval import run_write_eval
from evaluation.metrics import precision_at_k, recall_at_k, reciprocal_rank
from evaluation.personalization_eval import run_personalization_eval

pytestmark = pytest.mark.unit


def test_metric_functions() -> None:
    ranked = ["a", "b", "c", "d"]
    assert recall_at_k(ranked, ["b"], 3) == 1.0
    assert precision_at_k(ranked, ["b"], 2) == 0.5
    assert reciprocal_rank(ranked, ["c"]) == pytest.approx(1 / 3)
    assert reciprocal_rank(ranked, ["z"]) == 0.0


async def test_retrieval_eval_meets_threshold() -> None:
    report = await run_retrieval_eval()
    assert report["passed"]
    assert report["recall_at_k"] >= 0.9


def test_write_eval_meets_threshold() -> None:
    report = run_write_eval()
    assert report["passed"]
    assert report["accuracy"] >= 0.85


async def test_personalization_eval_shows_improvement() -> None:
    report = await run_personalization_eval()
    assert report["passed"]
    assert report["with_memory_coverage"] > report["baseline_coverage"]


async def test_isolation_eval_reports_no_failures() -> None:
    report = await run_isolation_eval()
    assert report["passed"]
    assert report["isolation_failures"] == 0
    assert report["filter_includes_user_id"]


async def test_run_all_and_write_reports(tmp_path) -> None:
    report = await run_all()
    assert report["all_passed"]
    json_path, md_path = write_reports(report, out_dir=tmp_path)
    assert json_path.exists()
    assert md_path.exists()
    assert "Evaluation Report" in md_path.read_text(encoding="utf-8")
