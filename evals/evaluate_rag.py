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

LangSmith integration: if `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY` are set,
each question evaluation is traced as a child run under a parent "ragas_evaluation"
run, with failure-stage classification in metadata. To include the question,
contexts, answer, and ground truth in run inputs/outputs for failure inspection,
pass `--langsmith-content` (or `LANGSMITH_EVAL_INCLUDE_CONTENT=true`); by default
`LANGSMITH_HIDE_INPUTS` / `LANGSMITH_HIDE_OUTPUTS` are respected and raw content
is never sent to LangSmith.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

try:
    from langsmith import Client
    from langsmith.run_trees import RunTree

    LANGSMITH_AVAILABLE = True
except ImportError:
    LANGSMITH_AVAILABLE = False
    Client = None
    RunTree = None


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


FAILURE_THRESHOLDS = {
    "context_recall_retrieval": 0.5,
    "context_recall_incomplete": 0.9,
    "context_precision_incomplete": 0.7,
    "faithfulness": 0.9,
    "answer_relevancy": 0.7,
    "overlap_retrieval": 0.3,
    "overlap_incomplete": 0.8,
}

_CONTENT_STOPWORDS = frozenset(
    {
        "amb", "aixo", "cal", "com", "dels", "del", "des", "els", "ens", "era",
        "es", "és", "ha", "han", "les", "més", "mes", "menys", "no", "per",
        "però", "pero", "poden", "qual", "que", "quin", "quins", "sense", "son",
        "són", "una", "unes", "vostre",
    }
)


def _content_tokens(text: str) -> set[str]:
    normalized = unicodedata.normalize("NFKD", text.lower())
    plain = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return {
        token
        for token in re.findall(r"[a-z0-9]+", plain)
        if len(token) > 2 and token not in _CONTENT_STOPWORDS
    }


def ground_truth_context_overlap(score_row: dict[str, Any]) -> float | None:
    """Deterministic fraction of ground-truth content words found in retrieved contexts.

    Used as a fallback signal when a Ragas judge metric is unavailable (e.g. a
    judge timeout), so classification still has evidence to work with.
    """
    reference = score_row.get("reference") or score_row.get("ground_truth") or ""
    contexts = score_row.get("retrieved_contexts") or score_row.get("contexts") or []
    reference_tokens = _content_tokens(reference)
    if not reference_tokens:
        return None
    context_tokens: set[str] = set()
    for context in contexts:
        if isinstance(context, str):
            context_tokens.update(_content_tokens(context))
    return len(reference_tokens & context_tokens) / len(reference_tokens)


def classify_failure_stage(
    score_row: dict[str, Any], diagnostic: dict[str, Any]
) -> dict[str, Any]:
    """Classify a question's failure stage using Ragas scores and app diagnostics.

    Priority order mirrors diagnosis of a RAG failure:
      1. `retrieval` — no relevant evidence was returned (zero chunks, no-evidence
         fallback, very low context_recall, or low ground-truth/context overlap).
      2. `incomplete_evidence` — some relevant evidence was retrieved, but part of
         the ground truth is missing or the retrieved set is noisy.
      3. `answer_generation` — evidence was sufficient, but the answer was
         unfaithful, off-topic, empty, or fell back.
      4. `ok` — no threshold breached.
    """
    t = FAILURE_THRESHOLDS
    eps = 1e-6  # ignore judge floating-point noise (e.g. 0.699999999965 vs 0.70)
    overlap = ground_truth_context_overlap(score_row)
    recall = _clean_number(score_row.get("context_recall"))
    precision = _clean_number(score_row.get("context_precision"))
    faithfulness = _clean_number(score_row.get("faithfulness"))
    relevancy = _clean_number(score_row.get("answer_relevancy"))
    status = diagnostic.get("generation_status", "ok")
    documents = diagnostic.get("documents_retrieved", len(score_row.get("contexts") or []))

    stage = "ok"
    reasons: list[str] = []

    if documents == 0 or status == "no_evidence":
        stage, reasons = "retrieval", ["no framework chunks retrieved"]
    elif recall is not None and recall < t["context_recall_retrieval"] - eps:
        stage = "retrieval"
        reasons = [f"context_recall={recall:.2f} < {t['context_recall_retrieval']:.2f}"]
    elif recall is None and overlap is not None and overlap < t["overlap_retrieval"] - eps:
        stage = "retrieval"
        reasons = [
            f"ground_truth_context_overlap={overlap:.2f} < {t['overlap_retrieval']:.2f} "
            "(context_recall unavailable)"
        ]
    else:
        if recall is not None and recall < t["context_recall_incomplete"] - eps:
            reasons.append(f"context_recall={recall:.2f} < {t['context_recall_incomplete']:.2f}")
        if precision is not None and precision < t["context_precision_incomplete"] - eps:
            reasons.append(f"context_precision={precision:.2f} < {t['context_precision_incomplete']:.2f}")
        if recall is None and overlap is not None and overlap < t["overlap_incomplete"] - eps:
            reasons.append(
                f"ground_truth_context_overlap={overlap:.2f} < {t['overlap_incomplete']:.2f} "
                "(context_recall unavailable)"
            )
        if reasons:
            stage = "incomplete_evidence"
        else:
            if faithfulness is not None and faithfulness < t["faithfulness"] - eps:
                reasons.append(f"faithfulness={faithfulness:.2f} < {t['faithfulness']:.2f}")
            if relevancy is not None and relevancy < t["answer_relevancy"] - eps:
                reasons.append(f"answer_relevancy={relevancy:.2f} < {t['answer_relevancy']:.2f}")
            if status in {"fallback", "empty_answer"}:
                reasons.append(f"generation_status={status}")
            if reasons:
                stage = "answer_generation"

    return {
        "stage": stage,
        "reasons": reasons,
        "ground_truth_context_overlap": round(overlap, 3) if overlap is not None else None,
    }


class TopKContextPrecision:
    """Factory for a Ragas ContextPrecision limited to the top-k ranked contexts.

    Public chat retrieves *all* framework chunks (94 today), while Ragas
    `context_precision` issues one LLM call per context. Capping the metric to
    the top-k relevance-ranked chunks bounds judge time and keeps the score
    meaningful (precision@k of the ranking). All retrieved contexts still go
    to synthesis, faithfulness, and context_recall, and to LangSmith traces.
    """

    @staticmethod
    def build(top_k: int | None = None):
        from ragas.metrics._context_precision import ContextPrecision

        limit = top_k or int(os.getenv("EVAL_CONTEXT_PRECISION_TOP_K", "10"))

        class _TopKContextPrecision(ContextPrecision):
            top_k = limit

            def _get_row_attributes(self, row: dict) -> tuple[str, list[str], str]:
                user_input, contexts, reference = super()._get_row_attributes(row)
                return user_input, contexts[: self.top_k], reference

        return _TopKContextPrecision()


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


def _init_langsmith_client(*, include_content: bool = False):
    """Initialize a LangSmith client for offline eval runs, if tracing is enabled.

    Raw content is only uploaded when `include_content` is explicitly requested;
    otherwise the client honors `LANGSMITH_HIDE_INPUTS` / `LANGSMITH_HIDE_OUTPUTS`.
    """
    if not LANGSMITH_AVAILABLE:
        return None
    if os.getenv("LANGSMITH_TRACING", "false").strip().lower() != "true":
        return None
    api_key = os.getenv("LANGSMITH_API_KEY")
    if not api_key:
        return None
    endpoint = os.getenv("LANGSMITH_ENDPOINT")
    project = os.getenv("LANGSMITH_PROJECT", "nutrition-rag")
    try:
        client = Client(
            api_key=api_key,
            api_url=endpoint,
            hide_inputs=False if include_content else None,
            hide_outputs=False if include_content else None,
        )
        try:
            client.read_project(project_name=project)
        except Exception:
            client.create_project(project_name=project)
        return client
    except Exception as exc:
        print(f"Warning: Failed to initialize LangSmith client: {exc}")
        return None


def _langsmith_question_inputs(eval_row: dict[str, Any], include_content: bool) -> dict[str, Any]:
    if not include_content:
        return {"question_hidden": True, "contexts_count": len(eval_row["contexts"])}
    return {"question": eval_row["question"], "contexts": eval_row["contexts"]}


def _langsmith_question_outputs(
    eval_row: dict[str, Any], score_row: dict[str, Any], classification: dict[str, Any],
    include_content: bool,
) -> dict[str, Any]:
    scores = {
        metric: _clean_number(score_row.get(metric))
        for metric in ("faithfulness", "context_precision", "context_recall", "answer_relevancy")
    }
    outputs: dict[str, Any] = {"scores": scores, "failure": classification}
    if include_content:
        outputs["answer"] = eval_row["answer"]
        outputs["ground_truth"] = eval_row["ground_truth"]
    return outputs


def main() -> None:
    _load_env()

    parser = argparse.ArgumentParser(description="Evaluate real RAG answers offline with Ragas")
    parser.add_argument("--dataset", type=Path, default=Path("evals/dataset.json"))
    parser.add_argument("--output", type=Path, default=Path("evals/results.json"))
    parser.add_argument("--db-url", default=None, help="Override DATABASE_URL for framework retrieval")
    parser.add_argument("--language", default="ca", help="Default response language for questions")
    parser.add_argument("--limit", type=int, default=None, help="Evaluate only the first N questions")
    parser.add_argument(
        "--langsmith-content",
        action="store_true",
        help="Include questions, contexts, answers, and ground truth in LangSmith run inputs/outputs",
    )
    args = parser.parse_args()

    include_content = args.langsmith_content or (
        os.getenv("LANGSMITH_EVAL_INCLUDE_CONTENT", "false").strip().lower() == "true"
    )
    langsmith_client = _init_langsmith_client(include_content=include_content)
    parent_tree = None
    if langsmith_client:
        try:
            records_count = len(_load_dataset(args.dataset))
            if args.limit is not None:
                records_count = min(records_count, args.limit)
            parent_tree = RunTree(
                name="ragas_evaluation",
                run_type="chain",
                inputs={"dataset": str(args.dataset), "num_questions": records_count},
                project_name=os.getenv("LANGSMITH_PROJECT", "nutrition-rag"),
                ls_client=langsmith_client,
                extra={"metadata": {"workflow": "ragas_eval", "language": args.language}},
            )
            parent_tree.post()
            print(f"LangSmith tracing enabled: parent run {parent_tree.id}")
            if not include_content:
                print(
                    "LangSmith run content hidden by LANGSMITH_HIDE_INPUTS/OUTPUTS; "
                    "pass --langsmith-content (or LANGSMITH_EVAL_INCLUDE_CONTENT=true) "
                    "to inspect questions, contexts, answers, and ground truth in the UI."
                )
        except Exception as exc:
            print(f"Warning: Failed to create LangSmith parent run: {exc}")
            langsmith_client = None
            parent_tree = None

    try:
        from datasets import Dataset
        from ragas import evaluate
        from ragas.metrics import answer_relevancy, context_recall, faithfulness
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

    child_trees = []
    if parent_tree:
        for i, (eval_row, diag) in enumerate(zip(eval_rows, diagnostics)):
            try:
                child = parent_tree.create_child(
                    name=f"ragas_question_{i+1}",
                    inputs=_langsmith_question_inputs(eval_row, include_content),
                    extra={
                        "metadata": {
                            "language": diag["language"],
                            "documents_retrieved": diag["documents_retrieved"],
                            "generation_status": diag["generation_status"],
                            "answer_chars": diag["answer_chars"],
                            "evaluation_index": i,
                        }
                    },
                )
                child.post()
                child_trees.append(child)
            except Exception as exc:
                print(f"Warning: Failed to create LangSmith child run for question {i+1}: {exc}")
                child_trees.append(None)

    llm, embeddings = _create_judge_llm_and_embeddings()
    # Serial judging avoids provider rate limits and the repeated 120s job timeouts
    # observed with concurrent workers.
    run_config = RunConfig(max_workers=1, timeout=240)
    result = evaluate(
        Dataset.from_list(eval_rows),
        metrics=[
            faithfulness,
            TopKContextPrecision.build(),
            context_recall,
            answer_relevancy,
        ],
        llm=llm,
        embeddings=embeddings,
        run_config=run_config,
    )
    df = result.to_pandas()
    score_rows = [
        {k: _clean_number(v) if not isinstance(v, (str, list)) else v for k, v in row.items()}
        for row in df.to_dict(orient="records")
    ]

    for diag, score_row in zip(diagnostics, score_rows):
        diag["failure"] = classify_failure_stage(score_row, diag)

    if parent_tree:
        for i, (eval_row, score_row, child) in enumerate(zip(eval_rows, score_rows, child_trees)):
            if child is None:
                continue
            try:
                child.end(
                    outputs=_langsmith_question_outputs(
                        eval_row, score_row, diagnostics[i]["failure"], include_content
                    ),
                    end_time=datetime.now(timezone.utc),
                )
                child.add_metadata(
                    {
                        "failure_stage": diagnostics[i]["failure"]["stage"],
                        "failure_reasons": diagnostics[i]["failure"]["reasons"],
                        "ground_truth_context_overlap": diagnostics[i]["failure"][
                            "ground_truth_context_overlap"
                        ],
                    }
                )
                child.patch(exclude_inputs=False)
            except Exception as exc:
                print(f"Warning: Failed to update LangSmith child run for question {i+1}: {exc}")
        try:
            failure_counts: dict[str, int] = {}
            for diag in diagnostics:
                stage = diag["failure"]["stage"]
                failure_counts[stage] = failure_counts.get(stage, 0) + 1
            parent_tree.end(
                outputs={
                    "summary": _summarize_scores(score_rows),
                    "num_questions": len(score_rows),
                    "failure_counts": failure_counts,
                },
                end_time=datetime.now(timezone.utc),
            )
            parent_tree.patch(exclude_inputs=False)
        except Exception as exc:
            print(f"Warning: Failed to end LangSmith parent run: {exc}")

    output = {
        "scores": score_rows,
        "summary": _summarize_scores(score_rows),
        "diagnostics": diagnostics,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote evaluation results to {args.output}")
    print(json.dumps(output["summary"], indent=2, ensure_ascii=False))
    print("Failure stages:", json.dumps([d["failure"]["stage"] for d in diagnostics]))


if __name__ == "__main__":
    main()
