"""Process-observability artifacts: sprint contracts and evaluator rubrics.

Artifacts are plain markdown files committed to the repository so generators and
evaluators can inspect the same agreement. Their stable ID (short SHA-256) and
full digest are attached as OpenTelemetry span attributes and stored in the local
harness trace JSON.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

CONTRACT = "contract"
RUBRIC = "rubric"

_HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*$")
_TABLE_ROW = re.compile(r"^\|(.+)\|$")


@dataclass(frozen=True)
class Artifact:
    kind: str
    path: str
    content: str
    sha256: str
    id: str
    title: str
    data: dict[str, object] = field(default_factory=dict)

    def span_attributes(self, prefix: str | None = None) -> dict[str, str]:
        """Return safe OTel attributes identifying this artifact."""
        key = prefix or f"harness.artifact.{self.kind}"
        return {
            f"{key}.id": self.id,
            f"{key}.sha256": self.sha256,
            f"{key}.path": self.path,
        }

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "path": self.path,
            "id": self.id,
            "sha256": self.sha256,
            "title": self.title,
            **self.data,
        }


def _sections(text: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        heading = _HEADING.match(line)
        if heading:
            current = heading.group(1).strip()
            sections.setdefault(current, [])
            continue
        if current and line and not line.startswith("<!--"):
            item = re.sub(r"^\s*[-*]\s+", "", line)
            sections[current].append(item)
    return sections


def parse_sprint_contract(text: str) -> tuple[str, dict[str, object]]:
    """Extract scope, verification standards, and exclusions from a contract."""
    sections = _sections(text)
    title = next(iter(sections), "Sprint Contract")
    data: dict[str, object] = {
        "scope": sections.get("Scope", []),
        "verification_standards": sections.get("Verification Standards", []),
        "exclusions": sections.get("Exclusions", []),
    }
    return title, data


def parse_evaluator_rubric(text: str) -> tuple[str, dict[str, object]]:
    """Extract dimension/grade rows from a markdown scoring rubric table."""
    sections = _sections(text)
    title = next(iter(sections), "Scoring Rubric")
    dimensions: list[dict[str, object]] = []
    in_table = False
    grades: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        match = _TABLE_ROW.match(line)
        if not match:
            in_table = False
            continue
        cells = [c.strip() for c in match.group(1).split("|")]
        if cells and cells[0].lower() in {"dimension", "criterion"}:
            grades = cells[1:]
            in_table = True
            continue
        if all(set(c) <= {"-", ":", " "} and c for c in cells):
            in_table = True
            continue
        if in_table and len(cells) >= 3:
            if grades:
                dimensions.append(
                    {
                        "dimension": cells[0],
                        "grades": dict(zip(grades, cells[1 : 1 + len(grades)])),
                    }
                )
    data: dict[str, object] = {"grades": grades, "dimensions": dimensions}
    return title, data


def load_artifact(path: str | Path, kind: str) -> Artifact:
    """Read, hash, and parse a contract or rubric artifact."""
    if kind not in {CONTRACT, RUBRIC}:
        raise ValueError(f"Unknown artifact kind: {kind!r}")
    file_path = Path(path)
    content = file_path.read_text(encoding="utf-8")
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    if kind == CONTRACT:
        title, data = parse_sprint_contract(content)
    else:
        title, data = parse_evaluator_rubric(content)
    return Artifact(
        kind=kind,
        path=str(file_path),
        content=content,
        sha256=digest,
        id=digest[:12],
        title=title,
        data=data,
    )
