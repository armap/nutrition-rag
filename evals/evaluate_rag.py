"""Offline RAG quality evaluation with Ragas (never run in the request path).

Usage (after installing the optional [eval] extra):
    .venv/bin/python -m evals.evaluate_rag --dataset evals/dataset.json --output evals/results.json

The dataset contains only `question` and `ground_truth` (verified against the
owner framework). For each question this runner executes the real application
pipeline (`retrieve_all_framework_chunks` + `synthesize_answer`, matching
`POST /api/public/chat`) to capture the actual retrieved `contexts` and generated
`answer`, then scores those with Ragas.

Requires a populated framework database (`DATABASE_URL`) and the app's LLM
credentials, plus LLM/embedding access for the Ragas judge metrics
(`faithfulness`, `context_precision`, `context_recall`, `answer_relevancy`).
`faithfulness` is the primary guard against fabricated citations (see AGENTS.md).
"""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
from typing import Any, Callable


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


def _load_dataset(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("Dataset must be a JSON list of records")
    required = {"question", "ground_truth"}
    forbidden = {"contexts", "answer"}
    for i, item in enumerate(data):
        if not isinstance(item, dict):
            raise ValueError(f"Record {i} must be an object")
        missing = required - set(item)
        if missing:
            raise ValueError(f"Record {i} missing fields: {sorted(missing)}")
        leaked = forbidden & set(item)
        if leaked:
            raise ValueError(
                f"Record {i} contains pre-defined {sorted(leaked)}; "
                "contexts and answers must come from running the application."
            )
    return data


def capture_app_records(
    records: list[dict[str, Any]],
    *,
    database_url: str | None = None,
    language: str = "ca",
    retriever: Callable[[str], list[Any]] | None = None,
    synthesizer: Callable[[str, list[Any], str], Any] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Run each question through the real retrieval + synthesis pipeline.

    `retriever` / `synthesizer` are injectable for deterministic tests; by
    default they call the exact functions used by `/api/public/chat`.
    """
    from app.api.routes import (
        PUBLIC_NO_EVIDENCE_ANSWER,
        PUBLIC_UNAVAILABLE_ANSWER,
        _public_message,
    )
    from app.retrieval.llm import sanitize_plain_text

    if retriever is None or synthesizer is None:
        from app.db.session import get_sessionmaker
        from app.retrieval.llm import synthesize_answer
        from app.retrieval.service import retrieve_all_framework_chunks

        sessionmaker = get_sessionmaker(database_url)

    def default_retriever(question: str) -> list[Any]:
        try:
            with sessionmaker() as session:
                return retrieve_all_framework_chunks(session, question)
        except Exception as exc:
            raise RuntimeError(
                "Could not retrieve framework chunks from DATABASE_URL; "
                "point DATABASE_URL (or --db-url) at a populated framework database"
            ) from exc

    def default_synthesizer(question: str, chunks: list[Any], lang: str) -> Any:
        return synthesize_answer(
            question=question,
            chunks=chunks,
            pubmed_articles=[],
            disclaimer="",
            plain=True,
            response_language=lang,
            trace_metadata={"workflow": "ragas_eval"},
        )

    retrieve = retriever or default_retriever
    synthesize = synthesizer or default_synthesizer

    eval_rows: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    for item in records:
        question = item["question"]
        lang = item.get("language", language)
        chunks = retrieve(question)
        contexts = [chunk.text for chunk in chunks]

        result = synthesize(question, chunks, lang)
        answer = ""
        status = "ok"
        if result is not None and getattr(result[0], "answer", None):
            answer = sanitize_plain_text(result[0].answer)
            if not answer:
                status = "empty_answer"
        if not answer:
            status = "no_evidence" if not chunks else (status if status == "empty_answer" else "fallback")
            answer = _public_message(
                PUBLIC_NO_EVIDENCE_ANSWER if not chunks else PUBLIC_UNAVAILABLE_ANSWER,
                lang,
            )

        eval_rows.append(
            {
                "question": question,
                "contexts": contexts,
                "answer": answer,
                "ground_truth": item["ground_truth"],
            }
        )
        diagnostics.append(
            {
                "question": question,
                "language": lang,
                "documents_retrieved": len(chunks),
                "generation_status": status,
                "answer_chars": len(answer),
            }
        )
    return eval_rows, diagnostics


def _clean_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _summarize_scores(rows: list[dict[str, Any]]) -> dict[str, float]:
    numeric_columns = [
        col
        for col in (rows[0].keys() if rows else ())
        if col not in {"question", "contexts", "answer", "ground_truth", "user_input", "response", "reference", "retrieved_contexts"}
    ]
    summary: dict[str, float] = {}
    for col in numeric_columns:
        values = [_clean_number(row.get(col)) for row in rows]
        finite = [v for v in values if v is not None]
        if finite:
            summary[col] = sum(finite) / len(finite)
    return summary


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

    parser = argparse.ArgumentParser(description="Evaluate real RAG answers offline with Ragas")
    parser.add_argument("--dataset", type=Path, default=Path("evals/dataset.json"))
    parser.add_argument("--output", type=Path, default=Path("evals/results.json"))
    parser.add_argument("--db-url", default=None, help="Override DATABASE_URL for framework retrieval")
    parser.add_argument("--language", default="ca", help="Default response language for questions")
    parser.add_argument("--limit", type=int, default=None, help="Evaluate only the first N questions")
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
    if args.limit is not None:
        records = records[: args.limit]
    if not records:
        raise SystemExit("Dataset is empty")

    if not (args.db_url or os.getenv("DATABASE_URL")):
        raise SystemExit("DATABASE_URL is required to retrieve real framework contexts (or pass --db-url)")

    eval_rows, diagnostics = capture_app_records(
        records, database_url=args.db_url, language=args.language
    )
    llm, embeddings = _create_judge_llm_and_embeddings()

    result = evaluate(
        Dataset.from_list(eval_rows),
        metrics=[faithfulness, context_precision, context_recall, answer_relevancy],
        llm=llm,
        embeddings=embeddings,
        run_config=RunConfig(max_workers=2, timeout=120),
    )
    df = result.to_pandas()
    score_rows = [
        {k: _clean_number(v) if not isinstance(v, (str, list)) else v for k, v in row.items()}
        for row in df.to_dict(orient="records")
    ]
    output = {
        "scores": score_rows,
        "summary": _summarize_scores(score_rows),
        "diagnostics": diagnostics,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote evaluation results to {args.output}")
    print(json.dumps(output["summary"], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
