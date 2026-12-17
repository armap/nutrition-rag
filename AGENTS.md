# Nutrition Research Assistant

## Project Purpose

Build a web application that answers nutrition-related questions using uploaded reference documents and relevant external scientific research.

## Technology

- Language: Python 3.14
- Virtual environment: `.venv`
- Version control: Git
- Remote repository: GitHub

## Core Requirements

- Support nutritional document ingestion.
- Index document content for retrieval-augmented generation (RAG).
- Suggest questions based on uploaded documents.
- Allow users to ask their own questions.
- Ground answers in retrieved evidence.
- Distinguish document claims from external research.
- Provide references for scientific claims.

## Engineering Constraints

- Prioritize reliable and reproducible results.
- Never fabricate scientific references.
- Clearly communicate uncertainty and conflicting evidence.
- Do not present research findings as medical advice.
- Keep secrets and API keys out of Git.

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
