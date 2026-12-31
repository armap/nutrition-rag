"""Tests for the offline Ragas evaluation harness (no Ragas/DB/LLM needed)."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from evals.evaluate_rag import _load_dataset, _summarize_scores, capture_app_records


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
