---
kind: development
id: development
title: Building and testing ToolScout
summary: Commands to install, test and build, and where settings are read.
---

# Building and testing ToolScout

## Build and test

| Task | Command | From |
|---|---|---|
| Install for development | `pip install -e ".[dev]"` | `.github/workflows/ci.yml` |
| Tests | `python -m pytest` | `pyproject.toml` |
| Tests in parallel | `python -m pytest -n 6` | `pytest-xdist` in the dev extra of `pyproject.toml` |
| Lint | `ruff check .` | `.github/workflows/ci.yml` |
| Docs | `mkdocs build --strict` | `.github/workflows/docs.yml` |
| Linux checks and package install | Docker build | `Dockerfile.test` |

Run the tests with the Python environment that has the dev extra installed.

The scripts in `benchmarks/` are not tests. Most start paid work at once; read
[benchmarks](areas/benchmarks.md) first.

## Baseline

Declined at recovery, so there is no recorded test result to compare with.

## Configuration

ToolScout reads `toolscout.toml` from the root of the project it serves. Defaults
and allowed keys are in `src/toolscout/config.py`, and
`docs/reference/configuration.md` explains each one.

| Name | Read in |
|---|---|
| `TOOLSCOUT_TOKEN`, or the name in `server.token_env` | `src/toolscout/web.py` |
| `TOOLSCOUT_SECRET`, or the name in `auth.secret_env` | `src/toolscout/auth.py` |
| `OPENAI_API_KEY`, or the name in an `api_key_env` setting | `src/toolscout/embeddings.py` |
| `OPENBLAS_NUM_THREADS`, `OMP_NUM_THREADS` | `src/toolscout/index.py` |
| `QDRANT_CLUSTER_URL`, `QDRANT_API_KEY`, `PINECONE_API_KEY` | `benchmarks/real/services.py` |
| `STARTER_DATABASE`, `STARTER_URL` | `examples/starter/` |
| `BILLING_API`, `BILLING_KEY` | `examples/use_cases/billing.py` |
