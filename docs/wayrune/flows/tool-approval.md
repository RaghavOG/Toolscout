---
kind: flow
id: tool-approval
title: Approving a tool
summary: From a marked function to an approved tool an agent can find, and what sends it back to review.
keywords: [approve tool, sync, allow, review, pending, changed code, needs approval again, new tool, blocked]
sources:
  - src/toolscout/registry.py
  - src/toolscout/scanner.py
  - src/toolscout/effects.py
  - src/toolscout/review.py
  - src/toolscout/cli.py
  - src/toolscout/index.py
---

# Approving a tool

Trigger: a developer runs `toolscout sync`, then `toolscout allow <id>` or
presses Approve on the page opened by `toolscout review`.

## Steps

1. `sync` reads the old list and parses the project's files, without running them `src/toolscout/registry.py#sync` `src/toolscout/scanner.py#scan`.
2. Detected effects decide whether each call will wait for a person `src/toolscout/registry.py:49`.
3. New tools become pending. Any change except the description resets an approved tool; a blocked one stays blocked `src/toolscout/registry.py:57`.
4. The list is replaced in one move `src/toolscout/registry.py:30`.
5. The developer approves.
   - `allow` sets the status only. It does not scan again `src/toolscout/cli.py:121`.
   - The page scans again and refuses if the tool changed since it was shown `src/toolscout/review.py#decide`.
6. Search is prepared: example requests are written and tools embedded, if those are switched on `src/toolscout/index.py#prepare`.
7. A running server notices the new list on its next search `src/toolscout/index.py#_catalog`. Loading and calling read the list and check the code hashes every time `src/toolscout/registry.py#usable`.

## When it fails

- **Code edited without a sync:** search still lists the tool, but loading or calling it is refused until `sync`. `allow` alone does not fix it `src/toolscout/registry.py:103`.
- **A shared helper changes:** every tool that imports it goes back to review `src/toolscout/scanner.py:141`.
- **A file does not parse:** its tools are kept but switched off `src/toolscout/registry.py:73`.
- **Approval settings change:** `approval.effects` and `approval.trusted` take effect at the next sync `src/toolscout/registry.py:46`.
- **Two commands at once:** there is no lock between processes, so one can overwrite the other's status, including a block `src/toolscout/registry.py:86`.
- **`allow a b` with a wrong id:** the tools before it stay approved. Running it again is safe `src/toolscout/cli.py:122`.
- **The model service is down:** the approval stands and search uses keywords. A failed embedding run stores nothing, so a retry pays for all of it again `src/toolscout/index.py:330`.
- **A blocked tool is deleted and restored:** it comes back as pending, not blocked `src/toolscout/registry.py:78`.

## Not followed

None.
