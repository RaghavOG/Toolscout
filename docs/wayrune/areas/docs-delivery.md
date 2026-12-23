---
kind: area
id: docs-delivery
title: Docs site, packaging and CI
summary: The documentation website, the Python package, and the GitHub workflows that test, publish docs and release.
keywords: [docs, website, MkDocs, GitHub Pages, CI, release, PyPI, TestPyPI, version, wheel, Docker, workflow, README, security policy, changelog]
sources:
  - docs/**
  - mkdocs.yml
  - README.md
  - SECURITY.md
  - CHANGELOG.md
  - pyproject.toml
  - Dockerfile.test
  - .dockerignore
  - .github/workflows/*
---

# Docs site, packaging and CI

## Where to start

- `pyproject.toml` what the package contains and needs.
- `.github/workflows/release.yml` how a version is published.
- `mkdocs.yml` how the site is built.

## How it is reached

| Workflow | Starts on | Does |
|---|---|---|
| `.github/workflows/ci.yml` | push to main, pull request, release | Docker build on Linux and direct install on Windows, Python 3.12 and 3.13 |
| `.github/workflows/docs.yml` | push to main, pull request, by hand | strict docs build; publishes to GitHub Pages from main only |
| `.github/workflows/release.yml` | tag `v*`, by hand | CI, build, then PyPI for a tag or TestPyPI by hand |

## What it depends on

- [Examples](examples.md) and `CHANGELOG.md`, which the docs include at build time.
- PyPI, TestPyPI and GitHub Pages, set up outside this repository `docs/project/releasing.md`.

## Rules that must hold

- A release tag equals `v` plus the version in `pyproject.toml` `.github/workflows/release.yml:27`.
- A missing included file or a broken link fails the docs build `mkdocs.yml:9` `mkdocs.yml:80`.
- The source package uses an explicit list, so local private files are not packed `pyproject.toml:37`.
- Publishing uses GitHub's identity, with no stored token `.github/workflows/release.yml:43`.

## Kept in step by hand

- The version: `pyproject.toml`, the badge in `docs/index.md`, and `CHANGELOG.md`.
- The security text: `SECURITY.md` and `docs/concepts/security-model.md`.
- Settings tables: `docs/reference/configuration.md` repeats `src/toolscout/config.py`.
- MCP tools and server instructions: `docs/reference/mcp-tools.md` repeats `src/toolscout/server.py`.
- Benchmark figures, on the pages listed in [benchmarks](benchmarks.md).
- Supported Python versions: the CI matrix and `pyproject.toml`.
- The MkDocs Material version range: `.github/workflows/docs.yml` and `pyproject.toml`.

## Watch out for

- The docs deploy does not wait for the tests `.github/workflows/docs.yml:36`.
- `docs/wayrune/` lies inside the website's source folder, is not in the site menu, and the build is strict about pages missing from the menu `mkdocs.yml:8` `mkdocs.yml:11`.

## Pages that disagree with the code

Trust the code. The security ones come first.

- `SECURITY.md:20`, `docs/concepts/security-model.md:55`: mode `none` listens only on this computer. That holds for the standalone server, not for `mount()` `src/toolscout/web.py:105`.
- `docs/guides/dangerous-tools.md:16`, `docs/reference/python-api.md:28`: dangerous tools are never offered over HTTP unless named. They are, on your own server with `register()` `src/toolscout/server.py:33`.
- `docs/index.md:86`: nobody approves their own request. That check is off by default `src/toolscout/config.py:32`.
- `docs/project/faq.md:12`: the list of what is sent to a model leaves out the search text and the tool examples `src/toolscout/index.py:283`.
- `docs/guides/approving-calls.md:43`, `docs/concepts/approvals.md:45`: revoking a user cancels waiting calls. They stay listed and fail when approved `src/toolscout/runner.py:64`.
- `docs/concepts/system-design.md:299`: an interrupted call is never left `running`. It can be `src/toolscout/runner.py:58`.
- `docs/concepts/static-analysis.md:66`: method calls match every project class. Common names are skipped `src/toolscout/effects.py:62`. The page also does not say that file reads go undetected.
- `docs/guides/search-tuning.md:31`, `docs/getting-started/quickstart.md:84`: command-line search shows what an unidentified caller sees. It shows every approved tool `src/toolscout/cli.py:129`.
- `docs/guides/custom-backends.md:74`: every custom function is checked at start. Only middleware and the limit counter are `src/toolscout/server.py:53`.
- `docs/reference/mcp-tools.md`: leaves out the `running` status, shows the wrong default for `limit`, and says results must already be JSON `src/toolscout/worker.py:48`.
- `docs/reference/files.md:8`: `index.db` holds the keyword index. It is only in memory `src/toolscout/index.py:57`.
- `docs/reference/configuration.md:111`, `docs/reference/configuration.md:168`: the skipped folders and the numpy thread setting are incomplete `src/toolscout/scanner.py:9` `src/toolscout/index.py:151`.
- `docs/guides/search-tuning.md:79`: a sentence stops at "See".

## Configuration

`NO_MKDOCS_2_WARNING`, and the Docker build argument `PYTHON`

## Changing it safely

Run `mkdocs build --strict` for docs and `Dockerfile.test` for packaging. No test
compares the reference pages with the code.
