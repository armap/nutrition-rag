"""Tests for the offline Ragas evaluation harness (no Ragas install needed)."""

import json
from pathlib import Path

import pytest

from evals.evaluate_rag import _load_dataset


def test_curated_dataset_is_valid():
    dataset = Path(__file__).resolve().parents[1] / "evals" / "dataset.json"
    records = _load_dataset(dataset)
    assert len(records) >= 2
    assert all(
        isinstance(r["question"], str)
        and isinstance(r["contexts"], list)
        and isinstance(r["answer"], str)
        and isinstance(r["ground_truth"], str)
        for r in records
    )


def test_load_dataset_validates_required_fields(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps([{"question": "Only question"}]), encoding="utf-8")
    with pytest.raises(ValueError, match="missing fields"):
        _load_dataset(path)
