# Nutrition Research Assistant

## Project Purpose

Build a web application that answers nutrition-related questions using the owner's nutrition framework document (Google Doc) and relevant external scientific research.

## Technology

- Language: Python 3.14
- Frontend: React, TypeScript, Vite
- Database: PostgreSQL with pgvector
- Version control: Git and GitHub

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
- Keep secrets and API keys out of Git (use environment variables or secret stores; never commit secrets).

## Working Agreements

- Read this file before making changes.
- Explain the implementation plan before substantial changes.
- Prefer small, verifiable changes.
- Run focused tests while iterating and the complete verification gate before declaring work complete.
- Do not claim completion without inspecting actual command output and exit status.
- Treat CI failures as actionable feedback; do not skip or weaken checks merely to obtain a passing result.

## Verification

Verification is an executable feedback loop. Before declaring a code task complete:

1. Run relevant focused tests while iterating.
2. Run `make test` for the complete backend and frontend test suites.
3. Run `make typecheck` and `make lint`.
4. Run `make build` to verify the production frontend build.
5. Run `make check` after the final code change. This is the unified gate for tests, type checking, linting, and production build.
6. Inspect command output and exit status. Fix failures caused by the change and rerun affected checks; do not hide, skip, or weaken checks merely to obtain a green result.
7. Report exact commands and outcomes. Distinguish passed, failed, and not-run checks, and explain environmental blockers.
8. Never claim that tests, type checking, linting, migrations, or builds passed unless the corresponding command was actually executed and its successful result observed.

### Verification commands and coverage

- `make test`: backend pytest suite and frontend Vitest suite.
- `make typecheck`: frontend TypeScript project check (`tsc -b`). No Python static type checker is currently configured.
- `make lint`: frontend ESLint checks. No Python linter is currently configured.
- `make build`: frontend production build (`tsc -b && vite build`).
- `make check`: runs tests, type checking, linting, and production build.

Run commands from the repository root. CI installs Python and frontend dependencies, starts PostgreSQL with pgvector, applies database migrations, and runs `make check`. CI uses isolated test credentials and deterministic hash embeddings; it must not require production API keys or Google service-account credentials.

### CI feedback loop

- GitHub Actions workflow: `.github/workflows/ci.yml`.
- CI runs on pushes to `main` and `chatgpt`, pull requests targeting `main`, and manual dispatch.
- A passing CI run verifies the configured automated checks in GitHub's runner environment. It does not by itself prove production credentials, third-party integrations, deployment configuration, or live user journeys work.
- Report a workflow as passed only after inspecting its completed run and successful job conclusion.
