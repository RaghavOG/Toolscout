---
kind: area
id: examples
title: Example projects
summary: Three sample projects; two are printed in the docs, and two are run by the tests.
keywords: [example, sample, starter, FastAPI, demo, shop, use case, refund, billing, reports, fixture]
sources:
  - examples/**
  - tests/test_use_cases.py
---

# Example projects

- `examples/shop/orders.py` a tiny in-memory shop, used as a test fixture and by the Docker package check.
- `examples/starter/` a FastAPI app with its own login, limits and five tools.
- `examples/use_cases/` tools for reports, operations, customer accounts and billing.

## Where to start

- `examples/starter/README.md` how the starter is set up and run.
- `tests/test_use_cases.py` how the use-case tools are exercised.

## How it is reached

- `tests/test_toolscout.py`, `tests/test_config.py` and `tests/test_cache.py` copy the shop.
- `Dockerfile.test` runs `sync`, `allow` and `search` on the shop.
- `docs/getting-started/fastapi-app.md` and `docs/use-cases.md` include the starter and use-case files as they are.

## What it depends on

The public API only: `tool`, `Caller` and `mount` `examples/starter/app.py`.

## Rules that must hold

- Do not rename these files. The docs include them by path and the docs build fails if one is missing `mkdocs.yml:80`.
- `examples/shop/orders.py` keeps `get_order`, `list_orders` and `refund_order`; tests use ids such as `orders:get_order` `tests/test_config.py:20`.
- The use-case demo rows are fixed by test totals `tests/test_use_cases.py#test_reports`.
- The two report tools stay in `approval.trusted`, or their calls wait for approval `examples/use_cases/toolscout.toml:4`.
- The starter runs from its own folder `examples/starter/app.py:22`.

## Watch out for

- The starter's demo keys are published in the repository. Anyone who copies it must replace its users `examples/starter/setup_db.py:12`.
- No test or CI job runs the starter.

## Configuration

`STARTER_DATABASE`, `STARTER_URL`, `BILLING_API`, `BILLING_KEY`, `OPENAI_API_KEY`

## Changing it safely

An edit here changes a published docs page. Run `tests/test_use_cases.py` and the
strict docs build; try the starter by hand.
