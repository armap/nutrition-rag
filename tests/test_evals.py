"""Tests for the offline Ragas evaluation harness (no Ragas/DB/LLM needed)."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from evals.evaluate_rag import (
    _langsmith_question_inputs,
    _langsmith_question_outputs,
    _load_dataset,
    _summarize_scores,
    capture_app_records,
    classify_failure_stage,
    ground_truth_context_overlap,
)


def test_curated_dataset_is_valid():
    dataset = Path(__file__).resolve().parents[1] / "evals" / "dataset.json"
    records = _load_dataset(dataset)
    assert len(records) >= 2
    assert all(
        isinstance(r["question"], str)
        and isinstance(r["ground_truth"], str)
        and "contexts" not in r
        and "answer" not in r
        for r in records
    )


def test_load_dataset_validates_required_fields_and_rejects_predefined_outputs(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps([{"question": "Only question"}]), encoding="utf-8")
    with pytest.raises(ValueError, match="missing fields"):
        _load_dataset(path)

    for field in ("contexts", "answer"):
        path.write_text(
            json.dumps([{"question": "q", "ground_truth": "gt", field: "predefined"}]),
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="pre-defined"):
            _load_dataset(path)


def test_capture_app_records_uses_retrieval_and_synthesis():
    records = [
        {"question": "Quina proteïna?", "ground_truth": "Depèn del pes"},
        {"question": "Cap evidència?", "ground_truth": "No n'hi ha"},
    ]
    chunks_by_question = {
        "Quina proteïna?": [SimpleNamespace(text="Context del marc sobre proteïna")],
        "Cap evidència?": [],
    }

    def retriever(question):
        return chunks_by_question[question]

    def synthesizer(question, chunks, lang):
        assert lang == "ca"
        return (SimpleNamespace(answer="La proteïna depèn del pes i l'activitat."), {}) if chunks else None

    rows, diagnostics = capture_app_records(records, retriever=retriever, synthesizer=synthesizer)
    assert rows[0]["contexts"] == ["Context del marc sobre proteïna"]
    assert rows[0]["answer"] == "La proteïna depèn del pes i l'activitat."
    assert rows[0]["ground_truth"] == "Depèn del pes"
    assert diagnostics[0]["documents_retrieved"] == 1
    assert diagnostics[0]["generation_status"] == "ok"
    assert rows[1]["contexts"] == []
    assert rows[1]["answer"] == "No tinc prou evidència per respondre aquesta pregunta ara mateix."
    assert diagnostics[1]["generation_status"] == "no_evidence"


def test_summarize_scores_ignores_non_finite_values():
    scores = _summarize_scores(
        [
            {"question": "q1", "faithfulness": 1.0, "answer_relevancy": float("nan")},
            {"question": "q2", "faithfulness": 0.5, "answer_relevancy": 0.8},
        ]
    )
    assert scores == {"faithfulness": 0.75, "answer_relevancy": 0.8}


def test_ground_truth_context_overlap_handles_accents_and_missing_data():
    row = {
        "reference": "Fermentar amb grans de kefir i refrigerar després",
        "retrieved_contexts": ["Barrejar la llet amb nòduls de kefir i refrigerar."],
    }
    assert 0 < ground_truth_context_overlap(row) < 1
    assert ground_truth_context_overlap({"reference": "", "contexts": []}) is None


def test_classify_failure_stage_distinguishes_retrieval_evidence_and_generation():
    diag = {"documents_retrieved": 2, "generation_status": "ok"}
    good = {
        "contexts": ["proteïna depèn del pes i activitat"],
        "reference": "La proteïna depèn del pes i l'activitat",
        "faithfulness": 1.0,
        "context_precision": 1.0,
        "context_recall": 1.0,
        "answer_relevancy": 0.9,
    }
    assert classify_failure_stage(good, diag)["stage"] == "ok"

    retrieval = {**good, "context_recall": 0.0}
    assert classify_failure_stage(retrieval, diag)["stage"] == "retrieval"
    assert classify_failure_stage(good, {"documents_retrieved": 0, "generation_status": "no_evidence"})["stage"] == "retrieval"

    incomplete = {**good, "context_recall": 0.75}
    result = classify_failure_stage(incomplete, diag)
    assert result["stage"] == "incomplete_evidence"
    assert any("context_recall" in reason for reason in result["reasons"])

    generation = {**good, "faithfulness": 0.4, "answer_relevancy": 0.5}
    assert classify_failure_stage(generation, diag)["stage"] == "answer_generation"

    # Judge scores are averages of float verdicts; tiny rounding error is not a failure.
    borderline = {**good, "context_precision": 0.699999999965}
    assert classify_failure_stage(borderline, diag)["stage"] == "ok"

    # Fallback overlap signal when the judge metric is unavailable (e.g. timeout).
    missing_metric = {k: v for k, v in good.items() if k != "context_recall"}
    assert classify_failure_stage(missing_metric, diag)["stage"] == "ok"
    assert classify_failure_stage({**missing_metric, "contexts": ["altre tema"]}, diag)["stage"] == "retrieval"


def test_langsmith_payload_respects_content_opt_in():
    row = {
        "question": "Quina proteïna?",
        "contexts": ["Context del marc"],
        "answer": "Resposta",
        "ground_truth": "Referència",
    }
    score = {"faithfulness": 1.0, "context_precision": None, "context_recall": 1.0, "answer_relevancy": 0.8}
    failure = {"stage": "ok", "reasons": [], "ground_truth_context_overlap": 0.9}

    hidden_inputs = _langsmith_question_inputs(row, include_content=False)
    assert "question" not in hidden_inputs and "contexts" not in hidden_inputs
    assert hidden_inputs["contexts_count"] == 1
    assert _langsmith_question_inputs(row, include_content=True)["question"] == row["question"]

    hidden_outputs = _langsmith_question_outputs(row, score, failure, include_content=False)
    assert "answer" not in hidden_outputs and "ground_truth" not in hidden_outputs
    assert hidden_outputs["failure"] == failure
    full_outputs = _langsmith_question_outputs(row, score, failure, include_content=True)
    assert full_outputs["answer"] == "Resposta"
    assert full_outputs["ground_truth"] == "Referència"
    assert full_outputs["scores"]["faithfulness"] == 1.0
