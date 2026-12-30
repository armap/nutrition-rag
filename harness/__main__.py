"""CLI for harness-level session traces and bottleneck reports.

Examples:
  python -m harness run --out .harness/traces/latest.json
  python -m harness run --e2e --out .harness/traces/e2e.json
  python -m harness analyze .harness/traces/latest.json --out .harness/reports/latest.md
"""

from __future__ import annotations

import argparse
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from harness.bottlenecks import DEFAULT_SLOW_MS, analyze_trace, format_report
from harness.verify import (
    DEFAULT_CONTRACT,
    DEFAULT_RUBRIC,
    DEFAULT_STEPS,
    e2e_steps,
    run_session,
)


def _parse_pairs(values: list[str], label: str) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for value in values:
        if "=" not in value:
            raise argparse.ArgumentTypeError(f"{label} must be NAME=VALUE, got {value!r}")
        name, target = value.split("=", 1)
        if not name.strip() or not target.strip():
            raise argparse.ArgumentTypeError(f"{label} must be NAME=VALUE, got {value!r}")
        pairs.append((name.strip(), target.strip()))
    return pairs


def _default_session_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"harness-{stamp}-{uuid.uuid4().hex[:6]}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Harness session/task/verification observability")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run = subparsers.add_parser("run", help="Run verification steps inside a traced session")
    run.add_argument("--session-id", default=None)
    run.add_argument("--task", default="Implement and verify task")
    run.add_argument("--contract", default=DEFAULT_CONTRACT)
    run.add_argument("--rubric", default=DEFAULT_RUBRIC)
    run.add_argument("--step", action="append", default=[], metavar="NAME=COMMAND")
    run.add_argument("--e2e", action="store_true", help="Include scripts/e2e_smoke.py (needs Postgres)")
    run.add_argument("--app-trace", default=None, help="JSON file of step-(a) app spans to analyze")
    run.add_argument("--out", default=".harness/traces/latest.json")
    run.add_argument("--report-out", default=None)
    run.add_argument("--slow-ms", type=int, default=DEFAULT_SLOW_MS)
    run.add_argument("--grade", action="append", default=[], metavar="DIMENSION=GRADE")
    run.add_argument("--evidence", action="append", default=[], metavar="DIMENSION=EVIDENCE")

    analyze = subparsers.add_parser("analyze", help="Analyze a saved harness trace JSON")
    analyze.add_argument("trace", help="Path to trace JSON")
    analyze.add_argument("--out", default=None, help="Write Markdown report here")
    analyze.add_argument("--slow-ms", type=int, default=DEFAULT_SLOW_MS)

    args = parser.parse_args(argv)

    if args.command == "analyze":
        trace = json.loads(Path(args.trace).read_text(encoding="utf-8"))
        report = analyze_trace(trace, slow_threshold_ms=args.slow_ms)
        markdown = format_report(report)
        if args.out:
            out = Path(args.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(markdown, encoding="utf-8")
        print(markdown, end="")
        return 0

    steps = _parse_pairs(args.step, "--step") or list(DEFAULT_STEPS)
    if args.e2e:
        steps.extend(e2e_steps())
    grades = dict(_parse_pairs(args.grade, "--grade"))
    rubric_evidence = dict(_parse_pairs(args.evidence, "--evidence"))
    report_out = args.report_out or str(
        Path(args.out).with_name(Path(args.out).stem + "-bottlenecks.md")
    )
    _, report, exit_code = run_session(
        session_id=args.session_id or _default_session_id(),
        task_name=args.task,
        contract_path=args.contract,
        rubric_path=args.rubric,
        steps=steps,
        out=args.out,
        report_out=report_out,
        app_trace=args.app_trace,
        grades=grades,
        rubric_evidence=rubric_evidence,
        slow_threshold_ms=args.slow_ms,
    )
    print(f"Harness trace: {args.out}")
    print(f"Bottleneck report: {report_out} ({report['finding_count']} findings)")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
