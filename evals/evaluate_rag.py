"""Offline RAG quality evaluation with Ragas (never run in the request path).

Usage (after installing the optional [eval] extra):
    .venv/bin/python -m evals.evaluate_rag --dataset evals/dataset.json --output evals/results.json

Requires LLM_PROVIDER / GOOGLE_API_KEY (or OpenAI-compatible settings) for
LLM-as-a-judge metrics. Metrics: faithfulness, context_precision,
context_recall, response_relevancy. `faithfulness` is the primary guard
against fabricated citations (see AGENTS.md).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def _load_dataset(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("Dataset must be a JSON list of records")
    required = {"question", "contexts", "answer", "ground_truth"}
    for i, item in enumerate(data):
        missing = required - set(item)
        if missing:
            raise ValueError(f"Record {i} missing fields: {sorted(missing)}")
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate RAG answers offline with Ragas")
    parser.add_argument("--dataset", type=Path, default=Path("evals/dataset.json"))
    parser.add_argument("--output", type=Path, default=Path("evals/results.json"))
    args = parser.parse_args()

    try:
        from datasets import Dataset
        from ragas import evaluate
        from ragas.metrics import (
            context_precision,
            context_recall,
            faithfulness,
            response_relevancy,
        )
    except ImportError as exc:
        raise SystemExit("Install optional eval dependencies: pip install '.[eval]'") from exc

    records = _load_dataset(args.dataset)
    if not records:
        raise SystemExit("Dataset is empty")

    dataset = Dataset.from_list(records)
    result = evaluate(
        dataset,
        metrics=[faithfulness, context_precision, context_recall, response_relevancy],
    )
    output = {
        "scores": result.to_pandas().to_dict(orient="records"),
        "summary": {k: v for k, v in result.items() if isinstance(v, (int, float))},
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote evaluation results to {args.output}")


if __name__ == "__main__":
    main()
