"""
Memory-write decision evaluation (Instructions section 23.2/23.3, Phase 19).

Runs the deterministic policy engine over labeled messages and checks that the
expected outcome is present. Includes the contradiction case (supersede).
"""

from typing import Any

from evaluation.datasets import CONTRADICTION_CASE, WRITE_CASES
from memory.long_term.schema import LongTermMemory, MemoryType
from memory.policy.decision_engine import DecisionEngine
from memory.policy.schemas import DecisionOutcome

ACCURACY_THRESHOLD = 0.85


def run_write_eval() -> dict[str, Any]:
    engine = DecisionEngine()
    results: list[dict[str, Any]] = []
    correct = 0

    for case in WRITE_CASES:
        message = str(case["message"])
        expected: DecisionOutcome = case["expected"]  # type: ignore[assignment]
        outcomes = {d.outcome for d in engine.decide(message=message)}
        ok = expected in outcomes
        correct += int(ok)
        results.append({"message": message, "expected": expected.value, "passed": ok})

    # Contradiction case (needs an existing memory).
    existing = [
        LongTermMemory(
            user_id="u",
            content=str(CONTRADICTION_CASE["existing_content"]),
            memory_type=MemoryType.PREFERENCE,
        )
    ]
    contradiction_outcomes = {
        d.outcome
        for d in engine.decide(
            message=str(CONTRADICTION_CASE["message"]), existing_memories=existing
        )
    }
    contradiction_ok = CONTRADICTION_CASE["expected"] in contradiction_outcomes
    correct += int(contradiction_ok)
    results.append(
        {
            "message": CONTRADICTION_CASE["message"],
            "expected": "write_structured",
            "passed": contradiction_ok,
        }
    )

    total = len(WRITE_CASES) + 1
    accuracy = correct / total
    return {
        "name": "memory_write",
        "accuracy": accuracy,
        "passed": accuracy >= ACCURACY_THRESHOLD,
        "cases": results,
    }
