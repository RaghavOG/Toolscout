---
kind: data
id: state
title: Calls, audit log and revocations (state.db)
summary: The SQLite file holding waiting and finished calls, the audit log, and revoked users and tokens.
keywords: [state.db, SQLite, calls, audit, revoked, pending, running, done, failed, denied, expiry, retention, custom store]
sources:
  - src/toolscout/state.py
---

# Calls, audit log and revocations (state.db)

Three tables, `calls`, `audit` and `revoked`, in the storage directory. Defined
in `src/toolscout/state.py#SqliteStore`. `storage.state` can replace it with a
custom store.

A call's status is `pending`, `running`, `done`, `failed` or `denied`.

## Who writes it

- `src/toolscout/runner.py#call` adds pending calls and `src/toolscout/runner.py#approve` moves them on.
- `src/toolscout/runner.py#_execute` writes audit events for each run.
- `src/toolscout/auth.py#revoke` adds revocations.

## Who reads it

- `get_call`, through `src/toolscout/runner.py#status`.
- `toolscout pending` and `toolscout log`, and the review page `src/toolscout/review.py#_waiting`.
- `src/toolscout/auth.py#is_revoked`, for each signed request and each approval.

## Rules that must hold

- Claiming a call is one conditional UPDATE, so it can run only once. A custom store must do the same `src/toolscout/state.py:69`.
- Expiry is worked out when reading. An expired call keeps the status `pending` in the table `src/toolscout/state.py:139`.
- Nothing moves a call out of `running` except the approval that started it `src/toolscout/runner.py#approve`.
- Arguments and results are stored unencrypted in `calls`. The audit table holds neither `src/toolscout/state.py:111`.
- A store used with signed tokens needs `revoke` and `revoked_at` `src/toolscout/state.py#can_revoke`.
