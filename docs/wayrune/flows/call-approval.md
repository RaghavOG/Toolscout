---
kind: flow
id: call-approval
title: Approving a waiting call
summary: How a person approves or denies a write an agent asked for, and how the agent gets the outcome.
keywords: [approve call, deny, pending, waiting call, get_call, write, stuck running, failed, revoked, code changed, approver]
sources:
  - src/toolscout/runner.py
  - src/toolscout/state.py
  - src/toolscout/worker.py
  - src/toolscout/review.py
  - src/toolscout/cli.py
  - src/toolscout/auth.py
  - src/toolscout/registry.py
---

# Approving a waiting call

Trigger: an agent's write is stored as pending (see [tool-call](tool-call.md)),
and a person runs `toolscout approve` or `deny`, or uses the review page.

## Steps

1. The person sees the call and its arguments with `toolscout pending` or on the review page `src/toolscout/review.py#_waiting`.
2. **Deny:** the call becomes `denied`. Nothing runs `src/toolscout/runner.py#deny`.
3. **Approve:** if `approval.approver_must_differ` is on, a name is required and must not be the asker's id `src/toolscout/runner.py:53`.
4. The call is claimed, moving from `pending` to `running`. Only one approval can win `src/toolscout/state.py:69`.
5. Everything is checked again: the asker's access was not revoked, their roles still allow the tool, the tool is still approved, and its code is the code that was there when they asked `src/toolscout/runner.py:64`.
6. The function runs once in a worker process `src/toolscout/runner.py#_execute`.
7. The outcome is stored as `done` with the result, or `failed` with a message `src/toolscout/runner.py:76`.
8. The agent reads it with `get_call`. Only the user who asked can see it `src/toolscout/runner.py#status`.

## When it fails

- **One call id runs at most once.** But a new request makes a new id with no duplicate check, so an agent that retries can get the same write approved twice `src/toolscout/state.py:110`.
- **`failed` does not mean nothing happened.** A timeout or an oversized result is recorded as failed after the function did its work `src/toolscout/runner.py:123`.
- **A call can stay `running` for ever.** The audit write after the claim and the final save are outside the error handling, and nothing recovers a call whose process was killed `src/toolscout/runner.py:58` `src/toolscout/runner.py:76`.
- **A failed check uses up the call.** After revoked access or changed code, the agent must ask again `src/toolscout/runner.py:70`.
- **The review page waits.** It holds one lock while a call runs, so other pages and decisions wait too `src/toolscout/review.py:209`.

## Not followed

None.
