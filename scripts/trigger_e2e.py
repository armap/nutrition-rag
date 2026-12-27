#!/usr/bin/env python3
"""Dispatch (and optionally wait for) the required GitHub end-to-end verification.

Used by the coding agent after the final commit on a PR (see AGENTS.md). A token
with Actions read/write permission is read from GITHUB_TOKEN or .env.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

API = "https://api.github.com"
WORKFLOW = "e2e.yml"
DEFAULT_REPO = "armap/nutrition-rag"
FIX_TOKEN = (
    "Fix: create a fine-grained GitHub PAT for armap/nutrition-rag with "
    "Actions: Read and write, set GITHUB_TOKEN in .env, then rerun."
)


def load_token() -> str:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token and Path(".env").is_file():
        for line in Path(".env").read_text().splitlines():
            if line.startswith("GITHUB_TOKEN="):
                token = line.split("=", 1)[1].strip().strip('"').strip("'")
                break
    if not token:
        raise SystemExit(f"E2E DISPATCH FAILED: GITHUB_TOKEN is not set. {FIX_TOKEN}")
    return token


def current_ref() -> str:
    try:
        ref = subprocess.check_output(["git", "rev-parse", "--abbrev-ref", "HEAD"], text=True).strip()
        return ref if ref and ref != "HEAD" else subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit(
            f"E2E DISPATCH FAILED: cannot read git ref ({exc}). "
            "Fix: run from the repository checkout or pass --ref <branch>."
        ) from exc


def api(method: str, path: str, token: str, payload: dict | None = None) -> tuple[int, dict]:
    body = None if payload is None else json.dumps(payload).encode()
    req = Request(
        API + path,
        data=body,
        method=method,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
        },
    )
    try:
        with urlopen(req, timeout=30) as resp:
            raw = resp.read().decode()
            return resp.status, json.loads(raw) if raw else {}
    except HTTPError as exc:
        detail = exc.read().decode()[:400]
        if exc.code in (401, 403):
            hint = FIX_TOKEN
        elif exc.code == 422:
            hint = "Fix: push the branch to origin and rerun with --ref <existing-branch>."
        else:
            hint = "Fix: check .github/workflows/e2e.yml and the GitHub response, then rerun."
        raise SystemExit(f"E2E DISPATCH FAILED: HTTP {exc.code} {detail}. {hint}") from exc
    except URLError as exc:
        raise SystemExit(
            f"E2E DISPATCH FAILED: {exc}. Fix: check network access to api.github.com and rerun."
        ) from exc


def wait_for_run(repo: str, ref: str, token: str, started: datetime, timeout: int) -> None:
    path = f"/repos/{repo}/actions/workflows/{WORKFLOW}/runs?event=workflow_dispatch&per_page=20"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        _, data = api("GET", path, token)
        for run in data.get("workflow_runs", []):
            created = datetime.fromisoformat(run["created_at"].replace("Z", "+00:00"))
            if created < started - timedelta(seconds=15):
                continue
            if run.get("head_branch") != ref and not str(run.get("head_sha", "")).startswith(ref):
                continue
            if run.get("status") != "completed":
                break
            url = run["html_url"]
            if run.get("conclusion") != "success":
                raise SystemExit(
                    f"E2E FAILED: {url} concluded {run.get('conclusion')}. "
                    'Fix: inspect the failed step logs there, fix the cause, commit the fix, '
                    'and rerun make e2e ARGS="--wait".'
                )
            print(f"E2E passed: {url}")
            return
        time.sleep(10)
    raise SystemExit(
        f"E2E WAIT TIMED OUT after {timeout}s. "
        f"Fix: inspect https://github.com/{repo}/actions/workflows/{WORKFLOW} "
        "and rerun with a longer --timeout."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Dispatch the GitHub e2e verification workflow")
    parser.add_argument("--ref", default=None, help="Branch or commit SHA (default: current git ref)")
    parser.add_argument("--repo", default=DEFAULT_REPO, help="GitHub owner/repo")
    parser.add_argument("--skip", action="store_true", help="Report a successful skip instead of running smoke")
    parser.add_argument("--wait", action="store_true", help="Wait for the run and report its conclusion")
    parser.add_argument("--timeout", type=int, default=600, help="Wait timeout in seconds")
    args = parser.parse_args()

    token = load_token()
    ref = args.ref or current_ref()
    started = datetime.now(timezone.utc)
    api(
        "POST",
        f"/repos/{args.repo}/actions/workflows/{WORKFLOW}/dispatches",
        token,
        {"ref": ref, "inputs": {"run_e2e": "false" if args.skip else "true"}},
    )
    print(f"E2E dispatched for {args.repo} @ {ref} (run_e2e={'false' if args.skip else 'true'})")
    print(f"Runs: https://github.com/{args.repo}/actions/workflows/{WORKFLOW}")
    if args.wait:
        wait_for_run(args.repo, ref, token, started, args.timeout)


if __name__ == "__main__":
    main()
