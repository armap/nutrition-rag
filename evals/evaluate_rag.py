"""Offline RAG quality evaluation with Ragas (never run in the request path).

Usage (after installing the optional [eval] extra):
    .venv/bin/python -m evals.evaluate_rag --dataset evals/dataset.json --output evals/results.json

Requires LLM_PROVIDER / GOOGLE_API_KEY (or OpenAI-compatible settings) for
LLM-as-a-judge metrics. Metrics: faithfulness, context_precision,
context_recall, response_relevancy (answer_relevancy). `faithfulness` is the primary guard
against fabricated citations (see AGENTS.md).
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


def _load_env() -> None:
    """Load .env file if present (does not override existing env vars)."""
    env_path = Path(".env")
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        # Strip inline comments for unquoted values (e.g. KEY=value # comment).
        if value and not value.lstrip().startswith(('"', "'")):
            value = value.split("#", 1)[0]
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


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


def _create_judge_llm_and_embeddings():
    """Create LangChain LLM + embeddings for Ragas evaluation."""
    from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
    from langchain_openai import ChatOpenAI, OpenAIEmbeddings

    provider = os.getenv("LLM_PROVIDER", "gemini").lower()
    model = os.getenv("LLM_MODEL", "gemini-2.0-flash")

    if provider == "gemini":
        api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError("GOOGLE_API_KEY required for LLM_PROVIDER=gemini")
        llm = ChatGoogleGenerativeAI(model=model, google_api_key=api_key, temperature=0)
        embedding_model = os.getenv("EMBEDDING_MODEL", "gemini-embedding-001")
        embeddings = GoogleGenerativeAIEmbeddings(model=embedding_model, google_api_key=api_key)
        return llm, embeddings
    elif provider == "openai":
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY required for LLM_PROVIDER=openai")
        llm = ChatOpenAI(model=model, api_key=api_key, temperature=0)
        embedding_model = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
        embeddings = OpenAIEmbeddings(model=embedding_model, api_key=api_key)
        return llm, embeddings
    else:
        raise ValueError(f"Unsupported LLM_PROVIDER: {provider}")


def main() -> None:
    _load_env()

    parser = argparse.ArgumentParser(description="Evaluate RAG answers offline with Ragas")
    parser.add_argument("--dataset", type=Path, default=Path("evals/dataset.json"))
    parser.add_argument("--output", type=Path, default=Path("evals/results.json"))
    args = parser.parse_args()

    try:
        from datasets import Dataset
        from ragas import evaluate
        from ragas.metrics import answer_relevancy, context_precision, context_recall, faithfulness
        from ragas.run_config import RunConfig
    except ImportError as exc:
        raise SystemExit("Install optional eval dependencies: pip install '.[eval]'") from exc

    # Gemini models used by this project do not support multiple candidates (n>1),
    # which answer_relevancy uses when strictness > 1.
    answer_relevancy.strictness = 1

    records = _load_dataset(args.dataset)
    if not records:
        raise SystemExit("Dataset is empty")

    llm, embeddings = _create_judge_llm_and_embeddings()

    dataset = Dataset.from_list(records)
    result = evaluate(
        dataset,
        metrics=[faithfulness, context_precision, context_recall, answer_relevancy],
        llm=llm,
        embeddings=embeddings,
        run_config=RunConfig(max_workers=2, timeout=120),
    )
    df = result.to_pandas()
    # Numeric columns are the metric scores
    summary = {}
    for col in df.columns:
        if col in {"question", "contexts", "answer", "ground_truth", "user_input", "response", "reference", "retrieved_contexts"}:
            continue
        try:
            summary[col] = float(df[col].mean())
        except Exception:
            continue
    output = {
        "scores": df.to_dict(orient="records"),
        "summary": summary,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote evaluation results to {args.output}")
    print(json.dumps(output["summary"], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
