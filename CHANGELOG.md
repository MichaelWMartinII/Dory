# Changelog

Recordamur was called Dory until version 2.0. Entries below that keep the old name.

## [2.0.1] — 2026-12-26

### Fixed
- **Links no longer disappear.** A link lost weight every day it went unused
  and was deleted about three weeks later, while facts last for months, so a
  memory kept since spring was mostly loose facts: 150 of 194 on a real one.
  A link between two current facts now weakens to a floor and stays. Only links
  to archived facts are pruned.
- **New facts link to what they are about.** A fact is linked to each project,
  person or tool it names ("AllergyFind", "SQLite"). A fact that names none is
  linked to facts sharing at least two key words, where one used to be enough
  and words like "time" or "/Users" tied unrelated facts together.
- **Your AI saves more without being asked.** Recordamur told it when to look
  things up but not when to save, so decisions mentioned in passing were often
  lost. In Claude Code, on 18 messages holding something worth keeping, it saved
  16 instead of 7. On 8 with nothing to keep, it saved nothing before or after.
- **Codex setup.** The docs named `config.yaml`, which Codex ignores. It is
  `~/.codex/config.toml`.

### Added
- `recordamur relink` links current facts that are linked to nothing, by the
  same rule. It previews unless you pass `--apply`.

## [2.0.0] — 2026-12-26

### Added
- **A memory your team can share.** `recordamur team serve` runs one memory that
  everyone's AI tools connect to over HTTP. Each person has their own key, which
  can be turned off without touching anyone else's. Every fact carries the name
  of whoever saved or changed it, in answers and on the map. It is a separate
  file from your own memory, and it refuses to listen beyond your computer
  without https unless you say so. `recordamur team log` lists what everyone's
  agents saved and corrected.
- **Unclear corrections are pointed out.** When a new fact looks like an old one
  with a different value but may not be, both are kept and the reply names the
  old one, so the agent can settle it.
- `recordamur backup` and `recordamur team backup` copy a memory safely while it
  is in use, check the copy, and never replace an existing file.
- Every push is tested on Python 3.11 to 3.13, with the oldest and newest
  supported MCP library, and both packages are built and installed.

### Renamed
- **Dory is now Recordamur**, Latin for "we remember". The package is `recordamur`, the
  main class is `Memory`, and the commands are `recordamur` and `recordamur-mcp`.
- The MCP tools are named `memory_query`, `memory_get` and so on.
- `MemoryAdapter` and `MemoryNode` replace `DoryMemoryAdapter` and
  `DoryMemoryNode`. Their `.dory` property is now `.memory`.
- JSON-LD exports use a `recordamur:` prefix. Older exports still import.

### Upgrading from Dory
- Memories in `~/.dory` are used where they are. Nothing is moved or copied.
- `DORY_*` settings still work. A `RECORDAMUR_*` setting wins if both are set.
- `dory-memory` 2.0 installs Recordamur and keeps the old import, commands and
  MCP tool names working.
- The browser extension's panel shortcut has a new name inside the browser, so
  set it again if you had changed it.

### Changed
- **The graph view is new.** Facts are shown as sentences, you can ask it any
  question and see how each answer was reached, and a date slider shows what was
  known on any day. A correction is highlighted above the value it replaced.
- It is one file that works offline. It used to need D3 from the web, and showed
  a plain list without it. `--remote-assets`, `--archived` and `allow_remote_js`
  are accepted but no longer do anything.
- The `mcp` extra needs version 1.30 or later. Older ones no longer load with
  current versions of their own dependencies.

### Fixed
- `recordamur forget --whole-word` matches terms only as whole words, so
  forgetting "nasa" no longer erases "nasal spray". Matching by part of a word
  is still the default, since it errs toward erasing too much.
- `recordamur forget` names the memory file it searched. "Nothing matches"
  against the wrong file looked the same as a finished erasure.
- More corrections are recognised: "runs Postgres 15" to "runs Postgres 16", and
  facts whose subject has a number in it ("The v3 launch is on…").
- A newer fact no longer outranks one that matches the question better.
- Correcting a fact to something already stored left two copies.
- `Memory()` ignored the database path setting and always used the default
  file, while the command line and servers used the setting.

## [1.4.0] — 2026-12-25

### Upgrading
- Restart `dory serve`, reload the browser extension, and paste the key from
  `~/.dory/serve.key` into its options. Scripts that call the API need the
  `Authorization` header.
- The docs used to name `~/.dory/engram.db`, while the real default is
  `~/.dory/dory.db`. They now match. If you set a path, keep it.

### Security
- **`dory serve` now needs an access key.** Any website open in your browser
  could read your memories while the server was running, and so could any
  other program on the machine. The first start creates a key in
  `~/.dory/serve.key`; send it as `Authorization: Bearer <key>`, or set
  `DORY_SERVE_KEY`. `/health` stays open but no longer shows the database path.
- Web pages can no longer read responses (the wildcard CORS header is gone).
- **Saving memories from browser chats is off until you turn it on.** The old
  "auto-extract" option was ignored. Because saving never worked (below), no
  chat was sent anywhere, but fixing one without the other would have sent
  every chat for extraction, even with the option off.

### Fixed — corrections
- **A short fact with a new value now replaces the old one when it is
  written.** "The API rate limit is 100 requests" then "… 250 requests" used
  to keep both until `consolidate`, and a moved deadline (June 30 to
  September 30, Q2 to Q3) was never resolved. The value has to follow a verb
  such as "is" or "has", so "Room 101 has a projector" does not replace
  "Room 102 has a projector". Events are replaced only when they state a plan,
  such as a deadline.
- A longer fact that differed only in a month was treated as a repeat and
  dropped. It is now stored as a correction.
- Consolidation no longer merges two facts that differ only in a value.

### Fixed — storage
- **Saving writes only what changed.** A program that had the memory open could
  undo an edit made by another one, or bring back a memory erased by it.
- Links moved to the surviving copy when duplicates were merged were not
  saved, so they were lost on the next load.
- Faster on large graphs. With 20,000 memories a query went from about 2.8 s to
  0.03 s and a save from 0.6 s to 0.2 s, not counting the time to open the file.

### Fixed — server, extension and MCP
- `POST /observe`, `/update` and `/ingest` rejected every request with a 422.
- `/ingest` ignored the Anthropic key and tried a local Ollama model. It also
  reported success when extraction failed; that is now a 502.
- The extension saves once per reply instead of once per streamed piece, and
  its "show panel automatically" option works. It read ChatGPT's message box in
  a way that fails when the box is not a plain text field.
- `dory-mcp` runs on `mcp` 2.x as well as 1.x. With 2.x it failed to start.
- Extraction and the benchmark scripts read replies from models that think
  before they answer.

### Changed
- The LongMemEval harness no longer tells the answerer each question's type.
  `--question-type-hints` restores that.

## [1.3.0] — 2026-11-03

Retrieval is now a budgeted index instead of a context dump, writes are split
into small facts, and a four-part review of that change (retrieval, write path,
public surface, and a copy of a real 203-node graph) found and fixed the bugs
below before release.

### Changed — retrieval
- **`query()` returns a ranked index**: one trimmed line per fact, each ending
  in an `#id`, capped at `budget_tokens` (default **800**; headers, footer and
  the "Also matched" line all count). `get(ids)` returns full text and links.
  The old sections (`## Current Values`, `[CURRENT VALUE]`, session summaries,
  always-included preferences) are gone. **This changes the output format** —
  `DoryMemory.query()` and REST `/query?with_ids=false` give the same index
  without ids for prompts that have no `get` tool.
- **Reading never reinforces.** Queries used to bump `activation_count` and
  `last_activated` on everything they touched, so a stale fact that had been
  looked up often outranked the correction written after it. Ranking now uses
  how recently a fact was *written*.
- **Conflicting results are flagged.** Among the top results, two facts that
  look like competing values for the same thing are ordered newest first and
  the older is marked `[may be outdated by #id]`.
- Facts reached only through graph links rank below every direct search match,
  and pieces of one write that were only reached by links share their best
  sibling's line (`+N more from the same note`). A piece the search matched
  always keeps its own line.
- Core ("Always-known") facts are shown even when nothing matches the topic,
  and are skipped when not written or reinforced in 180 days.
- Search index uses the porter stemmer (existing databases are migrated on
  open), so "mockup" finds "mockups"; long words also get a prefix term so
  "competitor" finds "competitive". Prefix `*` terms were silently stripped
  before — fixed. Version strings are matched as phrases ("v1.2.0" no longer
  means "1 OR 2 OR 0"), 2-letter acronyms ("DC", "AI") are kept, 1-digit
  numbers and all-stopword queries no longer match everything, and superseded
  versions no longer crowd the current one out of the search limit.
- Dates in result lines use local time (an evening write is not "tomorrow").

### Changed — writing
- **Long writes are split into small facts** instead of being silently
  truncated at ~1,000 characters. Each fact carries its subject (the markdown
  heading above it, or the name the text opens with), so "Models: Qwen3-14B…"
  stays "ElwinRansom — Models: Qwen3-14B…". Fenced code stays whole, YAML
  frontmatter is dropped, "(1) … (2) …" enumerations are not split, CJK and
  unbroken text are split without loss, and fragments like "It went fine."
  join the fact before them.
- **Write-time dedup no longer swallows corrections.** A fact worded like an
  existing one but with a different number, date or polarity is stored as a
  correction and supersedes the old fact (not for events, and never between
  pieces of the same write). MCP `dory_observe` reports it as "Corrected".
- `update(id, text)` supersedes a fact; an already-superseded id is followed to
  its current version (no forked history); empty text is rejected; long text is
  split. New MCP `dory_update` / `dory_get`, CLI `dory get` / `dory update` /
  `dory query --budget --no-ids`, REST `/get` / `/update` / `budget_tokens`.
- `dory tidy [--apply]` re-splits old long memories; `dory tidy --undo`
  reverses it. Tidy keeps no hidden copy of the original text.

### Fixed — consolidation
- **Consolidation archived facts that were not corrections.** Pieces of one
  write (a table's rows, a list's items) were superseding each other — a 4-row
  card table came out as 1 row. Siblings linked by `PART_OF` are now never
  compared, shared "Heading — " prefixes are ignored, facts with different
  leading labels ("v0.7.0: …" / "v0.8-MCP: …") are different subjects, and
  events are only retired by an explicit negation ("run 17" does not correct
  "run 16").
- **The decayer restored superseded facts** that had been read recently,
  making replaced values current again. A superseded fact now stays history.
- `PART_OF`, `SUPERSEDES` and `REFINES` edges no longer decay or get pruned
  (they used to vanish after ~33 idle days).
- Core memory is capped (5% of active facts, 5–25). It had grown to 46% of a
  real graph.
- Merging duplicates now carries `source_obs_ids` to the survivor.

### Fixed — erasure
- `forget` erases every fact split from the same write (`--only-matching` /
  `include_parts=False` to opt out). Forgetting a person used to leave their
  address and phone number behind as orphan facts.
- Erasure matches and audits text in node metadata. A tidied node's
  `original_content` used to survive `forget` while `verify()` reported the
  erasure as holding.
- The Observer no longer resets `source_obs_ids` when the write path hands it
  back an existing node, which left raw turns behind after `forget`.

### Fixed — other
- A long-lived second process saving a stale copy of the graph could
  un-archive a superseded fact. Save now keeps a newer `superseded_at`.
  (Stop other writers before `dory tidy --apply`; a stale copy can still write
  long originals back.)
- The legacy `activation.serialize` labelled supersessions backwards.

### Measured
A private benchmark (not published: its questions come from a personal
memory folder) against a 47-file Claude Code memory folder,
consolidated before scoring, default budget 800: tuning set 31/32, held-out
13/14, held-out #2 9/12 at ~785 tokens per question, versus markdown's index
at ~3,400 tokens per session (1/12 on held-out #2 from the index alone, 12/12
if the agent always opens the right file). New corrections section: the
current value is listed first in 5/6. **LongMemEval has not been re-run on
the 1.3 format.**

## [1.2.1] — 2026-09-18

### Fixed
- **Session summaries were silently truncated away on the Anthropic backend.**
  Summary calls capped output at 1024 tokens (narrative) and 512 (structured),
  but a summary of a real session runs longer — a 15,304-character session
  needed 1263. The JSON came back cut mid-key, `parse_llm_json` correctly
  rejected it, and the caller logged "JSON parse failed", which reads as a model
  formatting problem and sends the reader after the parser instead of the
  budget. Because `summarize()` and `summarize_session()` return `None` on
  failure and only log a warning, SESSION and SESSION_SUMMARY nodes were quietly
  absent from affected graphs — and those carry the `salient_counts` that
  counting questions depend on. Both caps are now `SUMMARY_MAX_TOKENS` (4096),
  matching the Observer.
- A response stopped at the token cap now reports `response truncated at
  max_tokens=N` instead of blaming the JSON parser.

Found by a 10-question benchmark run that logged the warning 13 times.

## [1.2.0] — 2026-09-18

### Fixed
- **A correction could not supersede the memory it corrected.** Consolidation
  handled memories that were *old*, not memories that were *wrong*. Supersession
  required Jaccard in [0.45, 0.82), a shared subject and a matching type, and
  only one shape passed: the same sentence with a single word swapped. A rename
  ("called Engram" → "called Dory", j=0.818), a negation ("uses X" → "does not
  use X", j=0.636) and a detailed correction of a terse claim (j=0.029) were all
  rejected. In one real graph a preference survived five months past the switch
  it described, and a belief called a project by a name dropped six months
  earlier — both reported as current by retrieval.
  - `_shared_subject` compared the first two significant words, so a rename
    (which changes word one) or a negation (which inserts one) failed
    positionally. It now uses content-word overlap anywhere in the text.
  - `_containment` complements Jaccard. Jaccard divides by the union, so the
    more carefully a correction is written the lower it scores against the terse
    claim it corrects — 108 words against 8 gave 0.029.
- **Deduplication could destroy the correction and keep the error.** A pair that
  crossed `dup_threshold` was merged, and `_merge_duplicates` hard-deletes the
  loser while keeping the *higher-salience* node. An entrenched wrong fact wins
  that every time: 0.655 salience across 39 activations against 0.356 and zero
  for the node fixing it. `_is_contradiction` now distinguishes a substitution
  ("Engram"/"Dory", each side holding a word the other lacks) or a negation from
  a pure elaboration ("Python for projects" / "Python for all projects").
  Contradicting pairs are never merged; they supersede by recency at any
  similarity. Elaborations still merge, unchanged.

### Added
- `containment_threshold` (default 0.7) and `_MIN_SIGNIFICANT`, a floor on how
  short a text may be before overlap comparison means anything. Found by running
  against a real 198-node graph: a one-word node like "SQLite" is wholly
  contained in any paragraph mentioning it, scoring 1.0, which proposed
  archiving every short concept node. Candidates there went 21 → 4, all genuine.
- 14 tests covering each rejected correction shape, the salience-versus-recency
  case, and both false-positive classes.

## [1.1.0] — 2026-09-18

### Added
- **Provable erasure** (`dory/erasure.py`) — the first operation in Dory that physically
  destroys data. `plan()` previews, `execute()` erases, and both cover every surface that
  holds content: nodes (in all zones), incident edges, the FTS index, the raw
  `observations` the nodes were extracted from, and derived `compressed_obs` summaries.
  Decay was never deletion — this is.
- **Hash-chained erasure receipts** — every erasure appends a receipt recording SHA-256
  hashes of the destroyed content, never the content. Each receipt carries its
  predecessor's hash, so editing or removing one breaks every receipt after it.
  New `erasure_receipts` table.
- **Two-part verification** — `verify_chain()` proves no receipt was altered or removed;
  `verify_erasure()` re-hashes live storage and proves the erased content is *still*
  absent. Exposed as `erasure.verify(path)`.
- **CLI: `dory forget`, `dory receipts`, `dory verify-erasure`** — `forget` previews by
  default and requires `--yes` to destroy. `--cascade` also erases nodes derived from an
  erased turn; `--retain-query` opts into storing the search term.
- **Node provenance** — the Observer now stamps `metadata["source_obs_ids"]` on extracted
  nodes, accumulating across reinforcements. This is the link erasure follows from a node
  back to the conversation turns that produced it. Forward-looking only: nodes written
  before this release have no provenance link.
- 39 tests covering planning, execution, receipts, chain tampering, content resurrection,
  and byte-level absence from disk.

### Fixed
- **Extraction silently produced nothing against a local model** — two causes, both
  swallowed. Gemma 4 through Ollama wraps its JSON in a ```json fence even when the
  request asks for bare JSON, which strict `json.loads()` rejects; and the 60s timeout
  was shorter than a real extraction on consumer hardware, where calls ran 65–93s. New
  `dory/pipeline/llm_util.py` centralises both: `parse_llm_json()` strips `<think>`
  blocks and fences before falling back to a brace scan, and `LLM_TIMEOUT` is 180s.
  `observer`, `reflector` and `summarizer` now share it instead of each carrying its own
  drifted copy of the parse. Extraction failures are logged rather than discarded.
  Found via a downstream integration whose graph held 52 raw observations and 0 nodes
  for five months.
- **README claimed a feature that did not exist** — the feature table advertised
  "Principled forgetting (decay + true deletion)" while the same document stated nothing
  is ever deleted and listed true forgetting as unbuilt. The table now separates decay
  zones from erasure, and both entries are accurate.
- **Erased bytes stayed recoverable on disk** — `PRAGMA secure_delete=ON` now zeroes freed
  pages, and erasure checkpoints the WAL and `VACUUM`s. Previously a deleted row was
  merely unlinked and readable with a hex editor.
- **Erased terms survived in the FTS index** — `store.save()` clears `nodes_fts` with
  DELETE, which leaves the terms in FTS5's shadow segment blobs (`nodes_fts_data`).
  Erasure now drops and rebuilds the index (`store.purge_fts_index()`).
- **The search query leaked the erased content** — receipts stored the query verbatim, and
  the query is usually the exact thing being erased. Receipts now keep only
  `query_hash` unless `retain_query=True`.

## [1.0.0] — 2026-06-04

### Benchmark
- **84.8% LongMemEval Oracle (424/500)** — all-time best, with Opus 4.8 extraction and answering
- Previous ceiling (v0.7–v0.9): 84.2% across six runs
- Temporal-reasoning: **90.2%** (+7.5pp vs v0.8)
- Single-session-assistant: **89.3%** (+8.9pp vs v0.8)
- Multi-session: 80.5% (+11.9pp vs v0.9.3 Haiku run; -3pp vs v0.8-MCP)

### Added
- **Supplementary FTS sweep in `query()`** — after spreading activation, a direct FTS
  search merges any active nodes matching the query that activation didn't reach.
  Catches low-salience nodes from older sessions for multi-session counting questions.
  `max_nodes` bumped 50→60. (`dory/session.py`)

### Fixed
- **Verbatim extraction from assistant turns** — Observer prompt now explicitly instructs
  extraction of indexed list items by exact position, physical/visual descriptions of named
  entities, and precise assistant outputs (moves, measurements, sequences) that a user may
  later quote back. Addresses the single-session-assistant regression identified in the
  v0.8-MCP audit. (`dory/pipeline/observer.py`)

## [0.9.3] — 2026-04-16

### Changed
- Updated demo GIF and added demo MP4 (`docs/demo.mp4`) showing Dory progression from early prototype to v0.9

## [0.9.2] — 2026-04-16

### Changed
- README cleanup: removed competitor comparisons, genericized code examples

## [0.9.1] — 2026-04-16

### Added
- **REST API server** (`dory serve`) — FastAPI HTTP server on `localhost:7341` exposing
  `/health`, `/query`, `/observe`, `/ingest`, `/stats`, `/nodes`. Enables browser
  extensions, non-MCP clients, and local network agents. Start with `dory serve [--port N]`.
  New optional dependency group: `pip install dory-memory[serve]`.
- **Browser extension** (`browser-extension/`) — Manifest V3 Chrome/Chromium extension
  with a floating memory sidebar for claude.ai, chatgpt.com, gemini.google.com, and
  perplexity.ai. Auto-queries Dory on page load and after each AI response. Includes manual
  Observe input, `Cmd+Shift+M` toggle shortcut, offline graceful degradation, and an
  options page. Load via `chrome://extensions → Load unpacked`.

### Changed
- **PREFERENCE and PROCEDURE nodes always included in context** — `_serialize_structured()`
  now surfaces all active PREFERENCE and PROCEDURE nodes unconditionally (top-15 each by
  salience), the same way SESSION and SESSION_SUMMARY nodes are always included. Previously
  these nodes depended entirely on spreading activation reaching them — if the FTS seed
  didn't match, they'd be invisible to the answerer.
- **Low-information turn skip** — `Observer.add_turn()` now detects and skips buffering for
  low-information turns (single-word acknowledgements like "ok", "thanks", "sure", "got it",
  short all-filler phrases). Turns are still logged to the episodic store but do not trigger
  LLM extraction. Reduces unnecessary API calls and extraction latency.

### Benchmark
- Spot check (50q) on `spot_sonnet_50.json`: **84.0%** (42/50, corrected to 86.0% after
  evaluator calibration fix on one borderline preference question).
- Preference retrieval fix confirmed working — PREFERENCE nodes now guaranteed in context.
  Remaining 0/3 preference failures are extraction quality gaps (Observer not capturing
  the specific titles/events the evaluator expects), not retrieval failures.

## [0.9.0] — 2026-04-15

### Added
- **REFINES edge type** — `EdgeType.REFINES` is now distinct from `SUPERSEDES`. A REFINES
  edge means the new node elaborates an existing node without replacing it (e.g. "uses FastAPI
  with PostgreSQL" REFINES "uses FastAPI" — both remain active). The `_is_elaboration()`
  heuristic in Observer distinguishes numeric-conflict supersession from non-numeric elaboration.
  Rendered in context under `## Elaborations` as `[ELABORATION] base → more specifically: specific`.
- **`dory explain` CLI command** — surface the full provenance chain for any node: what it
  supersedes, what supersedes it, REFINES relationships, archival metadata, and activation
  history. Accepts a node ID or a substring match. `dory explain <node_id_or_text>`

### Changed
- **Unified retrieval path** — `_route_query()` and all five query-type-specific context
  builders (`_temporal_context`, `_aggregation_context`, `_hybrid_context`,
  `_procedure_context`, `_preference_context`) are removed. `query()` now calls a single
  `_serialize_structured()` function that groups nodes by structural role (Current Values,
  Knowledge Updates, Elaborations, Preferences, Procedures, Working, Events, Session
  Summaries, Sessions, Context). The graph structure is self-describing — no routing
  heuristics needed.
- **Dead code removed** — all regex routing patterns (`_TEMPORAL_RE`, `_AGGREGATION_RE`,
  `_HYBRID_RE`, `_PROCEDURE_RE`, `_PREFERENCE_RE`) and associated helper functions
  (`_get_linked_summaries`, `_aggregate_counts`, `_format_summary_block`, `_dedup_similar`)
  removed from `session.py`. ~440 lines of dead code eliminated.

### Benchmark
- Architecture change only — no new 500q run. Last measured score: **84.2%** (v0.8-MCP).
  Unified retrieval is the architectural prerequisite for breaking the 84-85% ceiling.

## [0.8.1] — 2026-04-08

### Added
- **WORKING node type** — ephemeral session-scoped facts (current tasks, in-progress
  decisions, temporary states). Seeded at `activation_count=2` at creation, clearing
  `SALIENCE_FLOOR` immediately. Self-archives after consolidation if not reinforced.
  Addresses the single-session preference filtering problem for newly-extracted facts.
- **MCP visualization now loads D3.js** — `dory_visualize` MCP tool now passes
  `allow_remote_js=True`, enabling the full interactive force-directed graph in the
  browser instead of the static fallback view. (Was broken in 0.8.0.)

### Changed
- **Temporal context is chronologically ordered** — `_temporal_context()` now sorts
  EVENT nodes by `event_date` / `start_date` metadata rather than activation level.
  "Which happened first?" questions now see events in calendar order.
- **`flush()` renamed to `consolidate()`** — the primary method is now `consolidate()`;
  `flush()` is retained as a backward-compatible alias. `aconsolidate()` added;
  `aflush()` kept. The new name better describes the intent: decay, dedup, conflict
  resolution, archive management.

### Benchmark
- LongMemEval 500q (Sonnet extraction + claude-code-mcp answering): **84.2%** (421/500)
  — ties v0.7.0 best. Category gains: temporal-reasoning +7.5pp (82.7%), preference
  +13.3pp (70.0%), abstention +6.6pp (73.3%). Category regressions: single-session-assistant
  -12.5pp (80.4%, under investigation), knowledge-update -5.1pp (87.2%).

## [0.7.0] — 2026-04-05

### Added
- **Duration hints** — `serialize()` now accepts a `reference_date` parameter and
  annotates nodes with a `start_date` in metadata (e.g. `(~9 months, since 2023-03-01)`).
  All context builders (`_temporal_context`, `_hybrid_context`, `_aggregation_context`,
  `_preference_context`, `_procedure_context`) thread `reference_date` through to
  serialization.
- **Occurrence and amount hints** — Observer extracts `occurrence_count` and `amount`
  metadata fields. Repeated reinforcement increments the count; `serialize()` surfaces
  them as `(×3, $350,000)` inline annotations for aggregation and counting questions.
- **`start_date` extraction** — Observer prompt now extracts `start_date` for facts
  that imply a duration ("I've been at this job since March", "started medication last
  Monday"). Approximate ISO date is computed from session date when provided.
- **Implicit supersession** — Observer detects numeric-value conflicts without explicit
  update language (e.g. "pre-approval is $400k" following "$350k") using
  `_find_similar` at threshold 0.45 and `_extract_numeric_value`.
- **`supersedes_hint` and `amount` in Observer schema** — extraction prompt now asks
  for these fields explicitly, improving supersession chain accuracy.
- **Salience floor** — `serialize()` skips nodes with `activation_count > 0` and
  `salience < 0.1`, reducing noise from single-mention stale nodes in large graphs.

### Changed
- Visualization is now safe-by-default: generated HTML no longer loads remote
  D3.js unless explicitly requested. The default output is a local-only fallback
  view that still exposes node and edge data.
- `DoryMemory.visualize()` and `dory visualize` now support explicit opt-in to
  remote assets for the full interactive graph view.

### Benchmark
- LongMemEval 500q: **84.2%** (421/500) — flat vs v0.6 overall, with meaningful
  gains in knowledge-update (+5.1pp → 92.3%) and multi-session (+1.5pp → 85.7%).

### Repo cleanup
- Removed stale `benchmarks/eval_and_compare.sh`, which referenced missing benchmark files.
- Archived the local-only demo from `examples/live_chat.py` to `examples/archive/live_chat_legacy.py`.
- Moved historical user-experience reports from `tests/user_tests/` to `docs/archive/user-tests/`.
- Added `benchmarks/README.md` and `docs/REPO_CLEANUP_2026-03-29.md`.

## [0.3.8] — 2026-03-22

### Added
- `dory review-session` CLI command — reads a Claude Code session `.jsonl` transcript,
  strips tool calls / thinking blocks, pipes text turns through `Observer`, and writes
  extracted memories into the graph. Supports three source modes:
  - `--from-hook`: reads `transcript_path` from Claude Code Stop hook JSON on stdin
  - `--file PATH`: explicit transcript path
  - auto-detect: finds most recently modified `.jsonl` for the current project directory
- Processed sessions tracked in `~/.dory/reviewed_sessions.txt` to prevent double-extraction.
  Use `--force` to re-process.
- `benchmarks/evaluate_anthropic.py` (shipped in v0.3.7, added here for clarity) — Anthropic-backed
  LongMemEval evaluator, drop-in replacement when no OpenAI key is available.

### Changed
- Claude Code Stop hook now runs `review-session --from-hook` before `consolidate`, so every
  session is automatically extracted into the memory graph at session end.
  Config in `~/.claude/settings.json`.

## [0.3.7] — 2026-03-22

### Changed
- Observer `_SYSTEM_PROMPT` significantly expanded PREFERENCE guidance to fix two failure modes
  seen in LongMemEval `single-session-preference` questions:
  - **Classification misses**: lifestyle routines, viewing/listening habits, dietary choices, and
    avoidance constraints were being typed as CONCEPT or PROCEDURE instead of PREFERENCE. Now
    explicitly enumerated with examples (bedtime routines, Netflix stand-up specials, podcast genres,
    recipe ingredient choices as preference signals).
  - **Specificity loss**: nodes were being generalized (e.g. "User likes comedy" instead of
    "User prefers Netflix stand-up comedy specials with strong storytelling"). Added explicit
    anti-generalization rule: preserve genre names, platform names, brand names, time/frequency
    constraints, and qualifying conditions. Three WRONG/RIGHT examples added.
  - Also added PROCEDURE+PREFERENCE dual-extraction rule: when a procedure clearly reveals a
    personal preference, extract both node types.
- Targeted 30-question benchmark on `single-session-preference` subset: **18/30 = 60.0%**
  (Haiku extract + Haiku answer + Haiku judge). Note: this is a short-run indicative result;
  a full 500-question Sonnet run is incoming for a clean apples-to-apples comparison
  against the v0.3.0 baseline of 79.8%.

## [0.3.6] — 2026-03-22

### Fixed
- Routing: added `(?:what do|do) you think` to `_PREFERENCE_RE` so questions like
  "Do you think it might be my allergies?" and "What do you think about my training
  plan?" correctly route to preference context instead of plain graph mode.

## [0.3.5] — 2026-03-22

### Fixed
- Preference recall: `_PREFERENCE_RE` broadened to match actual recommendation question phrasing
  ("any advice on...", "can you suggest...", "any tips on...", "what should I..."). Previously,
  preference questions using generic language routed to plain graph mode and missed PREFERENCE
  nodes and SESSION narratives. Now routes to a dedicated `_preference_context()` function.
- Added `_preference_context()`: surfaces all PREFERENCE nodes first (regardless of activation
  level), then FTS-expanded semantic nodes, then full SESSION history. Ensures stored preferences
  are front-and-center when answering recommendation questions.
- Routing bug: `_PREFERENCE_RE` is now checked before `_TEMPORAL_RE` in `_route_query`. Previously,
  time words like "tonight" or "today" in preference questions ("any movie recommendations for
  tonight?") caused misrouting to episodic mode, producing empty context. Preference signal now
  takes priority over incidental temporal language.
- Observer (`_call_anthropic`): increased `max_tokens` from 1024 to 4096. Long conversations
  (>~15k chars) were producing truncated JSON responses that silently failed extraction — 0 nodes
  written, no error surfaced. Affected all Anthropic-backend users with lengthy sessions.

## [0.3.4] — 2026-03-21

### Fixed
- `DEFAULT_GRAPH_PATH` now resolves to `~/.dory/engram.db` instead of `site-packages/engram.db`. Previously, using `dory-mcp` or `DoryMemory()` without an explicit `db_path` would silently write the user's memory graph inside the Python package installation directory — ephemeral and wrong.
- MCP server now reports the correct `dory-memory` package version in the initialize handshake instead of the MCP library version.

### Changed
- README MCP setup section rewritten: shows `which dory-mcp` step (required for venv installs), canonical `--db ~/.dory/engram.db` form, `claude mcp list` verification step, `DORY_DB_PATH` env var, and Claude Desktop config.

## [0.3.3] — 2026-03-21

### Added
- `examples/demo_ollama.py` — fully local two-session memory demo using Ollama (no API key required). Auto-detects installed model, uses native Ollama backend.

### Fixed
- `think=False` added to `ollama.chat()` in `_call_ollama` — disables Qwen3 extended reasoning mode during extraction. Cuts extraction time ~3x (90s → 30s). Also fixes silent extraction failure when using `extract_backend="openai"` pointed at a local Ollama server (90s model response > 60s httpx timeout → 0 memories, no error message).

### Changed
- README: added `qwen3:8b` (5 GB) alongside `qwen3:14b` as a recommended extraction model
- README: added note that local Ollama extraction takes 15–60s per batch
- README: moved graph topology demo and Ollama demo to v0.3 shipped section; removed from v0.4 in-progress

## [0.3.2] — 2026-03-20

### Added
- `mem.visualize()` interactive graph with spreading activation query mode, edge type coloring, archived/superseded node rendering, and session summary chain
- `examples/demo_topology.py` — six live graph traversals demonstrating what spreading activation + typed edges can answer that flat/vector search cannot (supersession, chronicle, dependency, semantic path, provenance, belief grounding)
- Live demo hosted on GitHub Pages

### Changed
- README: result-first positioning, demo GIF, topology section

## [0.3.1] — 2026-03-20

### Changed
- PyPI description leads with benchmark result (+13pp, 79.8%)
- README opening rewritten: result first, 5-line temporal overwrite example
- Added DoryMemory.visualize() — one-liner to open graph in browser
- Added examples/quickstart.py — zero-dependency end-to-end example

## [0.3.0] — 2026-03-20

### Benchmark
- Full 500-question LongMemEval oracle run: **79.8%** (Sonnet/Sonnet), up from 66.8% in v0.1 (+13.0pp)
- Every category improved — no regressions
- temporal-reasoning: 46.6% → 75.9% (+29.3pp), largest absolute gain
- multi-session: 70.7% → 80.5% (+9.8pp)
- knowledge-update: 75.6% → 84.6% (+9.0pp)
- Beats Mem0 (68.4%) and Zep (71.2%) on full 500-question run

### Changed
- Version bump to 0.3.0

## [0.2.0] — 2026-03-19

### Added

**Episodic memory layer (SESSION_SUMMARY)**
- `SESSION_SUMMARY` node type with structured `salient_counts` metadata — enables reliable answers to counting questions without re-reading full session narratives
- `Summarizer.summarize_session()` — creates SESSION_SUMMARY nodes with compressed narrative, extracted counts, and provenance edges
- `SUPPORTS_FACT` and `MENTIONS` edge types — bidirectional provenance from SESSION_SUMMARY to the semantic nodes it grounds
- `TEMPORALLY_AFTER` / `TEMPORALLY_BEFORE` edge types — chronological chain linking SESSION_SUMMARY nodes across sessions

**Retrieval fusion**
- `_route_query()` — deterministic regex-based query routing (no LLM call): `graph` / `episodic` / `hybrid`
- `_get_linked_summaries()` — staged retrieval: spreading activation → SUPPORTS_FACT traversal → SESSION_SUMMARY injection
- `_format_summary_block()` — renders SESSION_SUMMARY nodes with date, narrative, and salient_counts including low-confidence warnings
- `_hybrid_context()` — semantic graph block + episodic summaries + trust hierarchy instruction
- `_PREFERENCE_RE` — routes personalized suggestion queries to hybrid mode for episodic context

**Behavioral preference synthesis**
- `Reflector._synthesize_behavioral_preferences()` — detects repeated behavioral patterns across sessions (keyword clusters appearing in 3+ nodes across 2+ dates) and synthesizes PREFERENCE nodes without LLM calls

**Count reliability**
- `Summarizer._cross_validate_counts()` — cross-validates salient_counts against EVENT nodes, flags uncertain counts with `count_confidence: low` metadata
- Low-confidence counts displayed with ⚠ warning in context injection

**Benchmark tooling**
- `benchmarks/compare_runs.py` — question-by-question comparison of two eval-results files
- `benchmarks/eval_and_compare.sh` — shell script: evaluate + compare in one command
- `benchmarks/ABLATION.md` — ablation study documenting component contributions
- `benchmarks/longmemeval.py` — ablation flags: `--no-session-summary`, `--no-session-node`

### Changed

- `Node` dataclass now has `metadata: dict` field (persisted as JSON in SQLite)
- `_ANSWER_PROMPT_TEMPORAL` updated to require explicit date arithmetic ("show your work")
- `_SUMMARY_SYSTEM_PROMPT` updated to count enumerated items even without explicit numbers
- Aggregation routing now takes priority over temporal routing within episodic mode

### Fixed

- SESSION memories now appear **after** semantic block in `_aggregation_context()` — prevents model anchoring on incomplete counts from session summaries
- `_TEMPORAL_RE` expanded to catch relative time patterns: "2 weeks ago", "last Saturday", "the past month"
- `question_date` now injected into answer prompts for accurate relative-time reasoning
- Observer `session_date` threading for correct EVENT node temporal ordering

## [0.1.0] — 2026-03-10

Initial release.
- Knowledge graph with spreading activation retrieval
- Observer pipeline (LLM-based memory extraction)
- Summarizer (SESSION nodes), Prefixer, Decayer, Reflector
- MCP server (5 tools)
- LangChain, LangGraph, and multi-agent adapters
- Async API throughout
- SQLite backend (FTS5 + optional sqlite-vec)
- JSON-LD export/import
# Unreleased

## Security / reliability hardening

- Switched persistence away from implicit full-snapshot deletion to explicit
  tombstone-based deletion, reducing the risk that a stale `Graph` instance
  wipes rows written by another process.
- Sanitized raw observations at write time and redact obvious prompt-injection
  content before it can be replayed through history/recent-observation paths.
- Replaced insecure `tempfile.mktemp()` usage in `examples/demo_topology.py`.
- Added `SECURITY.md` and `docs/HARDENING_2026-03-29.md`, including revert
  instructions for each hardening change.
