# Agent Memory Workflow

This repo can use `Captain Cuttle` as a real working memory layer for tools like Codex
and Claude Code instead of treating it as benchmark-only infrastructure.

## Goal

Keep durable project state outside the model:

- current priorities
- key decisions
- benchmark status
- open risks
- session summaries

That lets a new session recover context with a query instead of relying on the
base model to remember prior conversations.

## Recommended local setup

Use a repo-local database for this project:

```bash
cd /path/to/CaptainCuttle
export CAPTAINCUTTLE_DB_PATH="$PWD/.captaincuttle/captaincuttle.db"
```

The repo now ignores `.captaincuttle/`, so the local memory file and reviewed-session
state do not clutter git.

## Basic loop

At session start:

```bash
export CAPTAINCUTTLE_DB_PATH="$PWD/.captaincuttle/captaincuttle.db"
python captaincuttle_cli.py query "current Captain Cuttle project status"
```

When a durable fact or decision appears:

```bash
python captaincuttle_cli.py observe CONCEPT "Captain Cuttle repo-quality hardening and cleanup pass was pushed to origin/main on 2026-03-29"
python captaincuttle_cli.py observe EVENT "Current workstream is v0.6 benchmark-quality improvements"
python captaincuttle_cli.py observe BELIEF "LongMemEval full runs should be reserved for release-candidate checks due to cost"
```

At the end of a work session:

```bash
python captaincuttle_cli.py consolidate
```

## Claude Code session ingestion

`captaincuttle_cli.py review-session` can extract durable memories from Claude Code
session transcripts.

Manual review of the latest local session for this repo:

```bash
export CAPTAINCUTTLE_DB_PATH="$PWD/.captaincuttle/captaincuttle.db"
python captaincuttle_cli.py review-session
```

Manual review of a specific transcript:

```bash
python captaincuttle_cli.py review-session --file /path/to/session.jsonl
```

This is the cleanest current path for making Claude Code sessions durable
without manually re-entering every project decision.

## MCP usage

If Claude Code is configured with the Captain Cuttle MCP server, the agent should:

1. Call `memory_query` at the start of a session or topic switch.
2. Call `memory_observe` for durable facts, preferences, and project decisions.
3. Call `memory_consolidate` near the end of a work session.

That turns `Captain Cuttle` into shared task memory instead of passive storage.

## Current project seed state

The local repo memory should capture at least:

- `Captain Cuttle` is intended as persistent agent memory for tools like Codex and Claude Code.
- Repo hardening and documentation cleanup were committed and pushed on 2026-03-29.
- Remaining uncommitted work is benchmark-focused (`longmemeval.py`, activation,
  observer, summarizer, session, and working benchmark reports).
- Cheapest benchmark workflow is to iterate on spot checks before full 500-question runs.

## Revert

To stop using repo-local agent memory:

1. Unset `CAPTAINCUTTLE_DB_PATH`.
2. Delete `.captaincuttle/` locally.
3. Remove any shell alias or editor/task configuration that exports `CAPTAINCUTTLE_DB_PATH`.

No tracked source files depend on the presence of `.captaincuttle/`.
