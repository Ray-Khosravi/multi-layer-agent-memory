# Evaluation

Deterministic evaluation of the memory system. Every run produces the same
numbers (the fake embedding provider and rule-based policy are deterministic), so
reports are reproducible.

## Run

```bash
uv run python -m evaluation.end_to_end_eval
# writes evaluation/results/eval_report.json and eval_report.md
```

## What it measures

| Evaluation | Module | Metric | Threshold |
|------------|--------|--------|-----------|
| Retrieval quality | `memory_retrieval_eval.py` | Recall@k, Precision@k, MRR | recall@3 ≥ 0.90 |
| Memory-write decisions | `memory_write_eval.py` | decision accuracy (incl. contradiction) | ≥ 0.85 |
| Personalization | `personalization_eval.py` | preference-token coverage with vs without memory | improvement > 0 |
| User isolation | `isolation_eval.py` | cross-user leakage failures | 0 |

## Datasets

Hand-labeled fixtures in `evaluation/datasets/`:

- a small retrieval corpus with relevance labels per query,
- labeled write-decision messages (including a contradiction case),
- an isolation corpus with the same content under two users,
- personalization memories and expected preference tokens.

## Interpreting isolation

The isolation eval shows the security control quantitatively: an **unfiltered**
ranking surfaces another user's identical memory, but the **filtered** ranking
(scoped by `@user_id`, as real queries are) never does. `isolation_failures`
must be 0.

## Example report

```
| Evaluation     | Passed | Key metric          |
|----------------|--------|---------------------|
| retrieval      | ✅     | recall@3=1.00       |
| memory_write   | ✅     | accuracy=1.00       |
| personalization| ✅     | improvement=1.00    |
| isolation      | ✅     | failures=0          |
```

These are illustrative results from the deterministic fixtures, not a claim about
real-world LLM/embedding performance.
