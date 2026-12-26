# Nutrition Research Assistant

## Project Purpose

Build a web application that answers nutrition-related questions using the owner's nutrition framework document (Google Doc) and relevant external scientific research.

## Technology

- Language: Python 3.14
- Virtual environment: `.venv`
- Version control: Git
- Remote repository: GitHub

## Core Requirements

- Ingest the owner's nutrition framework from the configured Google Doc (no user document uploads).
- Index framework content for retrieval-augmented generation (RAG).
- Suggest questions based on the framework and common nutrition topics.
- Allow users to ask their own questions and follow-ups.
- Ground answers in retrieved evidence.
- Distinguish framework claims, external research, and clearly labeled expert/social sources.
- Provide references for scientific claims (e.g., PubMed PMID/URL) and never fabricate references.

## Engineering Constraints

- Prioritize reliable and reproducible results.
- Never fabricate scientific references or citations; only cite retrieved sources.
- Clearly communicate uncertainty and conflicting evidence.
- Do not present research findings as medical advice.
- Keep secrets and API keys out of Git (use `.env`, never commit secrets).

## Working Agreements

- Read this file before making changes.
- Explain the implementation plan before substantial changes.
- Prefer small, verifiable changes.
- Run relevant tests after changes.
- Do not claim completion without verification.

## Project State

See `PROGRESS.md` for completed work, current tasks, and blockers.

## Verification

Verification is an executable feedback loop, not a statement of intent. Before declaring any code task complete:

1. Run the relevant focused tests while iterating.
2. Run the complete test suite with `make test`.
3. Run `make typecheck` and `make lint`.
4. Run the full verification target `make check` after the final code change.
5. Inspect the command output and exit status. Fix failures caused by the change and rerun the affected checks; do not hide, skip, or weaken checks merely to obtain a green result.
6. Report the exact commands run and their outcomes. Distinguish passed, failed, and not-run checks, and explain environmental blockers.
7. Never claim that tests, type checking, linting, or full verification passed unless the corresponding command was actually executed and its successful result observed.

### Verification commands and current coverage

- `make test`: backend pytest suite and frontend Vitest suite.
- `make typecheck`: frontend TypeScript project check (`tsc -b`). The repository does not currently configure a Python static type checker; do not describe Python tests or syntax compilation as Python type checking.
- `make lint`: frontend ESLint checks. A Python linter is not currently configured; do not claim Python lint coverage.
- `make check`: runs tests, type checking, and linting as one required final gate.

Run commands from the repository root. The Makefile uses `.venv/bin/python` for backend checks and npm for the frontend. If the virtual environment or frontend dependencies are missing, report that prerequisite rather than silently substituting a different environment.
