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

Before declaring a task complete:

1. Run `pytest`.
2. Check that all tests pass.
3. Report any failures honestly.
4. Never claim tests passed without running them.
