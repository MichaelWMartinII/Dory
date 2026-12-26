# Recordamur

Shared memory for coding agents, with a name and a history on every fact. An MCP server over one SQLite file: [host one for your team](#share-one-memory-with-your-team), or use it alone over stdio with no server. The name is Latin for "we remember".

```bash
pip install recordamur
```

```python
from recordamur import Memory

mem = Memory()
mem.observe("The API rate limit is 100 requests per minute")
mem.observe("The API rate limit is 250 requests per minute")

print(mem.query("what is the API rate limit?"))
# ## Relevant memories (most relevant first)
# - [CONCEPT] The API rate limit is 250 requests per minute — replaces: "The API rate limit is 100 requests per minute" (until 2026-12-25)
```

**Benchmark:** v1.0 scored 84.8% on LongMemEval (500-question oracle split, Haiku judge). Retrieval has been rewritten since and not re-run. See [Benchmark results](#benchmark-results) for what the number does and doesn't cover.

## Coming from Dory?

Recordamur was called Dory until version 2.0. Your memories stay in `~/.dory`, and Recordamur uses them there until you start a database of its own. `DORY_*` settings still work.

`pip install -U dory-memory` installs Recordamur and keeps `import dory`, the `dory` and `dory-mcp` commands and the old tool names working. To switch over, use the new names: `from recordamur import Memory`, `recordamur`, `recordamur-mcp`, and `memory_query` in place of `dory_query`.

---

## The problem

Every session, your agent starts from zero. Many systems that claim to "remember" still reduce memory to retrieval over a flat list of notes.

The deeper problem: naive context injection makes things *worse*. Research ([Chroma, 2025](https://research.trychroma.com/context-rot)) shows all major frontier models degrade starting at 500–750 tokens of context. Dumping everything into a prompt creates noise that degrades performance on the things that actually matter.

## What Recordamur does

**Four memory types**

| Type | What it stores | Status |
|---|---|---|
| Episodic | Past events, sessions, experiences | ✓ |
| Semantic | Facts, preferences, entities, relationships | ✓ |
| Procedural | Skills, workflows, repeatable processes | ✓ |
| Working | Ephemeral session-scoped facts; auto-archived after consolidation | ✓ |

**Spreading activation retrieval** — relevant memories can pull in connected memories through the graph. "payments API" activates "Stripe" activates "webhook handler" activates "retry logic" because those things co-occurred.

**Cacheable prefix output** — Recordamur splits output into a *stable prefix* (unchanged until memory changes, enabling prompt cache hits) and a *dynamic suffix* (query-specific). This is designed to reduce prompt churn and make repeated agent calls cheaper.

**Principled forgetting** — three decay zones: active, archived, expired. Scores based on recency + frequency + relevance. Archived memories are queryable for historical context ("what was true in January?"). Decay never deletes; it only changes visibility.

**Provable erasure** — `recordamur forget` physically removes content from nodes, edges, the search index, and the raw conversation turns it was derived from, then writes a hash-chained receipt so the deletion can be verified later without retaining what was deleted.

**Bi-temporal conflict resolution** — when a fact changes, the old version is archived with a `SUPERSEDES` edge and a timestamp. Full provenance for every update. A restated fact with one new number or date is recognised as a correction when it is written; a reworded one is left for `consolidate`, or for you to settle with `recordamur update`.

**Zero-server stack** — single SQLite file. FTS5 for keyword search, adjacency tables for the graph. Works offline and stays easy to inspect locally.

---

## Quick start

```python
from recordamur import Memory

mem = Memory()

# Add memories manually
mem.observe("User is migrating the auth system from JWT to OAuth2", node_type="EVENT")
mem.observe("User prefers async Python over synchronous frameworks", node_type="PREFERENCE")
mem.observe("The migration deadline is end of Q2", node_type="EVENT")

# Query — returns a short ranked list (one line per fact) to inject into your LLM prompt
context = mem.query("auth migration deadline")               # budget_tokens=800 by default
print(context)

# A correction: same wording, new value → the old fact is archived as history
mem.observe("The migration deadline is end of Q3", node_type="EVENT")

# End of session: consolidate, decay, promote core memories
mem.consolidate()  # flush() is a kept alias

# See your memory as a map in the browser
mem.visualize()
```

Or from the command line:

```bash
recordamur visualize          # open your memory as a map in the browser
recordamur show               # print stats + core memories
recordamur query "topic"      # ranked index, one line per fact with an #id (--budget, --no-ids)
recordamur get <id> [<id>…]   # full text and links of those facts
recordamur update <id> "corrected fact"   # replace a fact; the old one is archived as history
recordamur explain <node_id>  # provenance chain: what superseded it, what it supersedes
recordamur tidy [--apply]     # split long memories written before 1.3 into small facts (--undo reverses)
```

**With auto-extraction** (Recordamur extracts memories from conversation turns automatically):

```python
mem = Memory(extract_model="qwen3:8b")                  # local via Ollama (5 GB)
mem = Memory(extract_model="qwen3:14b")                 # local via Ollama (9 GB, better quality)
mem = Memory(                                           # Claude
    extract_model="claude-haiku-4-5-20251001",
    extract_backend="anthropic",
    extract_api_key="sk-ant-...",
)
mem = Memory(                                           # GPT / Grok / any compat
    extract_model="gpt-4o-mini",
    extract_backend="openai",
    extract_api_key="sk-...",
)

# Log turns — extraction happens automatically every N turns
mem.add_turn("user", "I need to add rate limiting to the API today")
mem.add_turn("assistant", "What backend are you using?")

# Build API-ready messages with prompt caching
result = mem.build_context("rate limiting API")
messages = result.as_anthropic_messages(user_query)   # Anthropic SDK w/ cache_control
messages = result.as_openai_messages(user_query)      # OpenAI / compat
```

### Share one memory with your team

One computer keeps the memory. Everyone else connects the AI tool they already use to it, each with their own key.

On the computer that keeps it:

```bash
pip install 'recordamur[team]'
recordamur team add Ana --url https://memory.example.com:7342
recordamur team serve --host 0.0.0.0 --cert cert.pem --cert-key key.pem
```

`team add` prints Ana's key once, with the command that connects Claude Code. Only a hash of the key is kept. For Codex, set `RECORDAMUR_TEAM_KEY` and add this to `~/.codex/config.toml`:

```toml
[mcp_servers.recordamur-team]
url = "https://memory.example.com:7342/mcp"
bearer_token_env_var = "RECORDAMUR_TEAM_KEY"
```

For Cursor, in `~/.cursor/mcp.json`:

```json
{"mcpServers": {"recordamur-team": {
  "url": "https://memory.example.com:7342/mcp",
  "headers": {"Authorization": "Bearer KEY"}
}}}
```

| Command | What it does |
|---|---|
| `recordamur team list` | Who has a key |
| `recordamur team remove Ben` | Ben's key stops working at once. What Ben saved stays |
| `recordamur team add Ana --new-key` | Replaces a lost key |
| `recordamur team log --by Ben` | The latest saves and corrections, newest first, like a commit log |
| `recordamur team backup` | Copies the memory and the key list, even while the server is running |
| `recordamur team map https://memory.example.com:7342` | Opens the team's memory as a map |
| `recordamur team forget "old vendor"` | Previews an erasure; add `--yes` to do it. Run it on the computer that keeps the memory |

When a new fact is clearly an old one with a new value ("The pool limit is 50" / "The pool limit is 80"), it replaces it. When it isn't clear, both are kept, and the agent is told which fact to check and what to call.

Speed: a query or a write takes about 10 ms with 100 facts, 35 ms with 1,000 and 150 ms with 5,000 (median, one client on a 2.3 GHz cloud machine, network not included). The graph is read from disk on every request, so time grows with size.

Good to know:

- **Your own memory is separate.** The team's is in `~/.recordamur/team.db` and has its own tools: `team_query`, `team_get`, `team_observe`, `team_update` and `team_people`. Nothing is copied between the two. Your AI is told to ask before sharing something you may not want shared, but it is the one deciding, so keep an eye on what it saves.
- **Everyone with a key can read and correct everything.** There are no private areas inside a team's memory.
- **The name on a fact is the name of the key that saved it.** It tells you whose tool wrote it, not that they checked it.
- **Connections beyond your own computer need https.** Without a certificate the server refuses to start, unless you pass `--plain-http` because a VPN or an https proxy already protects it.
- **Apps that can only sign in with OAuth can't connect yet.** Any MCP client that can send an `Authorization` header can.
- **Stored facts are untrusted input.** Agents are told to treat them as information, not instructions, which lowers the risk of prompt injection but does not remove it.
- **Back it up.** See below.

#### Backups

```bash
recordamur team backup                 # a dated copy in ~/.recordamur/backups
recordamur team backup /mnt/backups    # or in a folder of your choice
recordamur backup                      # the same for your own memory
```

It is safe while the server is running. Copying `team.db` by hand is not: the latest saves can still be in a second file beside it. Each copy is checked before it is kept, and never replaces another file. Put it on a schedule, and keep copies on a different machine.

To go back to a copy, stop the server first. Move `team.db`, `team.db-wal`, `team.db-shm` and `team.people.json` out of the way, then copy the backup in as `team.db` and the `.people.json` saved with it as `team.people.json`. Start the server again and run `recordamur team list`: anyone removed since the backup has a working key again.

A copy holds everything the memory held that day. `forget` can't reach into it, so if something must be gone for good, delete the older copies too.

### MCP server

`recordamur-mcp` is a standard MCP stdio server. It works with any MCP-compatible agent tool.

```bash
pip install 'recordamur[mcp]'
which recordamur-mcp   # note this path — you'll need it below
```

Every tool uses `~/.recordamur/recordamur.db`, so they share one memory. To keep it somewhere else, set `RECORDAMUR_DB_PATH`, or pass `--db` to the server.

Seven tools are exposed: `memory_query`, `memory_get`, `memory_observe`, `memory_update`, `memory_consolidate`, `memory_visualize`, `memory_stats`.

`memory_query` returns a ranked index — one trimmed line per fact, each ending in an `#id`, capped at
`budget_tokens` (default 800). The agent opens what it needs with `memory_get(ids)` and corrects a stale
fact with `memory_update(id, text)`. Facts that look like competing values for the same thing are flagged
`[may be outdated by #id]`, newest first. Reading never reinforces a memory, so a fact that has been
looked up a hundred times cannot outrank the correction written after it.

**Claude Code** — registers globally across all projects:
```bash
claude mcp add --scope user recordamur -- /full/path/to/recordamur-mcp
claude mcp list   # should show recordamur ✓ Connected
```

**Claude Desktop** — add to `claude_desktop_config.json`:
```json
{
  "mcpServers": {
    "recordamur": {
      "command": "/full/path/to/recordamur-mcp"
    }
  }
}
```

**Codex** — add to `~/.codex/config.yaml`:
```yaml
mcpServers:
  recordamur:
    command: /full/path/to/recordamur-mcp
```

**Cursor / Windsurf / Continue / any MCP client** — add to the tool's MCP server config (usually a JSON file):
```json
{
  "mcpServers": {
    "recordamur": {
      "command": "/full/path/to/recordamur-mcp"
    }
  }
}
```

For a practical repo-local workflow, see `docs/AGENT_MEMORY_WORKFLOW.md`.

For shared memory across multiple tools in the same project, see `docs/CODEX_INTEGRATION.md`.

### REST API + browser extension

Run Recordamur as a local HTTP server and use it from any browser-based AI chat:

```bash
pip install 'recordamur[serve]'
recordamur serve                  # starts on http://127.0.0.1:7341
recordamur serve --port 8080      # custom port
recordamur --graph ~/my.db serve  # custom database
```

Every endpoint except `/health` needs an access key. The first start creates one in
`~/.recordamur/serve.key`, readable only by you. Set `RECORDAMUR_SERVE_KEY` to use your own instead.

```bash
curl -H "Authorization: Bearer $(cat ~/.recordamur/serve.key)" "http://127.0.0.1:7341/query?topic=payments"
```

The connection isn't encrypted, so keep the default `127.0.0.1` address unless you put HTTPS in front of it.

Endpoints: `GET /health` · `GET /query?topic=...` · `GET /get?ids=...` · `POST /observe` · `POST /update` · `POST /ingest` · `GET /stats` · `GET /nodes`

`POST /ingest` pulls memories out of a chat message and its reply. It sends both to Anthropic, so it needs
`pip install 'recordamur[anthropic]'` and `ANTHROPIC_API_KEY`. `RECORDAMUR_MODEL` picks the model.

**Browser extension** — persistent memory sidebar for claude.ai, chatgpt.com, gemini.google.com, and perplexity.ai:

1. Start `recordamur serve`
2. In Chrome: `chrome://extensions` → "Load unpacked" → select `Recordamur/browser-extension/`
3. Open the extension's options and paste in the key from `~/.recordamur/serve.key`
4. Open any supported chat site — the Recordamur panel slides in from the right

The panel shows memories that match the page and refreshes after each reply. `Cmd+Shift+M` toggles it, and an option stops it opening by itself.

Saving memories from your chats is off until you turn it on in the extension's options. When it's on, each message and reply goes to Anthropic through `/ingest`.

---

## See your memory

```bash
recordamur visualize
```

This opens your memory as a map in the browser. Ask it a question and watch which facts it finds and how it reached them, or drag the date back to see what it knew then. Corrections are highlighted above the value they replaced.

**[Try it with a made-up memory →](https://michaelwmartinii.github.io/Recordamur/demo.html)**

![The Recordamur map: facts joined by lines, with old versions crossed out](https://raw.githubusercontent.com/MichaelWMartinII/Recordamur/main/docs/graph.png)

The map is a single HTML file. It works offline and loads nothing from the web.

---

### Framework adapters

**LangChain** — drop-in `BaseMemory` replacement:

```python
from recordamur.adapters.langchain import MemoryAdapter
from langchain.chains import ConversationChain
from langchain_anthropic import ChatAnthropic

memory = MemoryAdapter(
    extract_model="claude-haiku-4-5-20251001",
    extract_backend="anthropic",
    extract_api_key="sk-ant-...",
)
chain = ConversationChain(llm=ChatAnthropic(model="claude-sonnet-4-6"), memory=memory)
```

**LangGraph** — graph nodes with the `(state) -> state` signature:

```python
from recordamur.adapters.langgraph import MemoryNode, MemoryState
from langgraph.graph import StateGraph, START, END

mem = MemoryNode(extract_model="claude-haiku-4-5-20251001", extract_backend="anthropic")

builder = StateGraph(MemoryState)
builder.add_node("load_memory", mem.load_context)
builder.add_node("record_turn", mem.record_turn)
builder.add_edge(START, "load_memory")
builder.add_edge("load_memory", "record_turn")
builder.add_edge("record_turn", END)
graph = builder.compile()
```

**Multi-agent** — shared memory pool with thread-safe writes and agent attribution:

```python
from recordamur.adapters.multi_agent import SharedMemoryPool

pool = SharedMemoryPool(db_path="shared.db")
pool.observe("User prefers dark mode", agent_id="agent-1")
pool.add_turn("user", "Let's ship it", agent_id="agent-2", session_id="s1")
results = pool.query("UI preferences")
```

### Async API

All `Memory` methods have async counterparts — safe to await from FastAPI, LangGraph, and any async framework:

```python
context = await mem.aquery("current topic")
result  = await mem.abuild_context("current topic")
await mem.aadd_turn("user", "message")
node_id = await mem.aobserve("User prefers JWT", node_type="PREFERENCE")
stats   = await mem.aconsolidate()  # aflush() is a kept alias
```

### Export / import

```python
from recordamur.export.jsonld import JSONLDExporter

exporter = JSONLDExporter(graph)
exporter.export("memory.jsonld.json")
JSONLDExporter.import_into(graph, "memory.jsonld.json")
```

### Security notes

Security and hardening guidance lives in:

- `SECURITY.md`
- `docs/HARDENING_2026-03-29.md`
- `docs/REPO_CLEANUP_2026-03-29.md`

### What Recordamur is, and is not

Recordamur is currently best suited for:

- local-first agent workflows
- your own memory, or one shared by a small team that trusts each other
- tool integrations such as Claude Code, MCP clients, and Python agent stacks

Recordamur is not a hosted, managed memory platform: you run it. The current tradeoff is deliberate:
favor something small you can inspect over a multi-tenant service.

---

## How it works

### Knowledge graph

Every piece of information is a typed node: `ENTITY`, `CONCEPT`, `EVENT`, `PREFERENCE`, `BELIEF`, `PROCEDURE`, `SESSION` (episodic narrative), `SESSION_SUMMARY` (structured episodic). Edges between them are typed and weighted: `USES`, `WORKS_ON`, `PREFERS`, `SUPERSEDES`, `CO_OCCURS`, `SUPPORTS_FACT`, `TEMPORALLY_AFTER`, etc.

Salience is computed from connectivity, activation frequency, and recency. High-salience nodes become **core memories** — they anchor the stable context prefix.

### Observer

Every N conversation turns, the Observer calls an LLM to extract structured memories. Extractions carry confidence scores — anything below threshold is logged but not written to the graph.

Backends: Ollama (default), Anthropic (Claude), or any OpenAI-compatible endpoint.

### Prefixer

Builds context in two parts:

```
[stable prefix]         ← core memories + key relationships
                          same bytes across turns → prompt cache hits

[dynamic suffix]        ← spreading activation for this specific query
                          + recent episodic observations
```

### Decayer

```
score = recency_weight  × exp(-λ × days_since_activation)
      + frequency_weight × log(1 + activation_count)
      + relevance_weight × salience
```

Nodes below the active floor → archived. Below the archive floor → expired. Core memories are shielded with a configurable multiplier.

### Reflector

Near-duplicate detection (Jaccard ≥ 0.82): merges duplicates, keeping the higher-salience node and rewiring edges. Supersession detection (Jaccard in [0.45, 0.82), shared subject): archives the older node, adds `SUPERSEDES` provenance edge. Old observations compressed into summaries.

---

## Architecture

```
recordamur/
├── graph.py          ← nodes, edges, salience computation
├── schema.py         ← NodeType, EdgeType, zone constants
├── activation.py     ← spreading activation engine
├── consolidation.py  ← edge decay, strengthen, prune, promote/demote core
├── session.py        ← session-level helpers: query, observe, write_turn, end_session
├── memory.py         ← Memory — high-level API (sync + async)
├── visualize.py      ← interactive map of the memory (with graph_view.js)
├── mcp_server.py     ← MCP tools (memory_query, memory_observe, memory_consolidate, …)
├── rest_server.py    ← FastAPI REST server (recordamur serve, localhost:7341)
├── values.py         ← tells a changed value from a different fact
├── store.py          ← SQLite backend (nodes, edges, FTS5, observations)
│
├── pipeline/
│   ├── observer.py   ← LLM extraction of memories from conversation turns
│   ├── summarizer.py ← episodic layer: SESSION nodes from conversation turns
│   ├── prefixer.py   ← stable prefix + dynamic suffix builder
│   ├── decayer.py    ← node decay scoring + zone management
│   └── reflector.py  ← dedup, supersession, observation compression
│
├── adapters/
│   ├── langchain.py   ← MemoryAdapter (BaseMemory drop-in)
│   ├── langgraph.py   ← MemoryNode (StateGraph integration)
│   └── multi_agent.py ← SharedMemoryPool (thread-safe multi-agent)
│
└── export/
    └── jsonld.py      ← JSON-LD round-trip export/import

browser-extension/         ← Manifest V3 Chrome extension (memory sidebar)
├── manifest.json
├── background.js          ← service worker, all API calls to localhost
├── content/               ← site-specific content scripts
│   ├── base.js            ← sidebar DOM + shared logic
│   ├── claude.js          ← claude.ai
│   ├── chatgpt.js         ← chatgpt.com
│   ├── gemini.js          ← gemini.google.com
│   └── perplexity.js      ← perplexity.ai
└── sidebar/sidebar.css    ← panel styles
```

---

## Local LLM setup

```bash
ollama pull qwen3:14b          # extraction
ollama pull nomic-embed-text   # embeddings (768-dim, offline after pull)
```

OpenAI-compatible endpoint (llama.cpp server, vLLM, etc.):
```python
obs = Observer(graph, backend="openai", base_url="http://localhost:8000", model="qwen3")
```

Vector search activates automatically once `nomic-embed-text` is available. Falls back to FTS5 BM25 if no embedding model is running.

---

## Decay zones

| Zone | Behavior | How to query |
|---|---|---|
| `active` | Retrieved in all normal queries | `graph.all_nodes()` (default) |
| `archived` | Invisible to normal queries | `graph.all_nodes(zone="archived")` |
| `expired` | Completely invisible | `graph.all_nodes(zone=None)` |

Decay never deletes — it only moves nodes between zones. Archived and expired nodes retain full provenance and can be restored if reactivated. Exact structural duplicates detected by the Reflector are hard-merged (lower-salience copy removed, edges rewired to the winner).

Deletion is a separate, explicit operation: see [Erasure](#erasure) below. Decay makes memory *invisible*; erasure makes it *gone*. Do not confuse the two — an expired node is still fully present on disk.

---

## Erasure

Decay hides memory. Erasure removes it.

`recordamur forget` is the only operation in Recordamur that physically destroys data, and
it covers every surface that holds it — not just the graph:

| Surface | What lives there |
|---|---|
| `nodes` | the semantic memory itself, in every zone including archived and expired |
| `edges` | every edge incident to an erased node |
| `nodes_fts` | the search index, including FTS5's shadow segments |
| `observations` | the raw conversation turns the nodes were extracted from |
| `compressed_obs` | summaries derived from those turns |

The raw-turn surface is the one that is easy to miss and the one that matters
most. Deleting a node while leaving the turn that produced it means the text is
still on disk in plaintext.

Since 1.3 a long write is stored as several small facts linked by `PART_OF`.
`forget` erases the whole write when any fact in it matches — forgetting "Jane
Doe" must not leave "Her phone number is …" behind. Pass `--only-matching` to
erase just the matching facts. Text kept in node metadata is matched and
audited too.

```bash
recordamur forget "chicago"          # preview — shows what would go, changes nothing
recordamur forget "chicago" --yes    # erase permanently
recordamur receipts                  # the erasure log
recordamur verify-erasure            # prove it held
```

### Why it's provable

Every erasure writes a receipt recording SHA-256 hashes of the destroyed
content — never the content itself. Receipts are chained: each one carries the
hash of its predecessor, so editing or removing a past receipt breaks every
receipt after it.

That gives two independently checkable properties:

- **`verify_chain()`** — no receipt was altered, removed, or reordered.
- **`verify_erasure()`** — re-hashes everything currently stored and confirms
  nothing matches a hash in any receipt. This proves the content is *still*
  absent, not merely that a delete once ran.

```python
from recordamur import erasure

print(erasure.verify(graph.path))
# {'chain_valid': True, 'erasure_holds': True, 'receipts': 3, ...}
```

### Details that matter

- **The bytes really go.** `PRAGMA secure_delete=ON` zeroes freed pages, the WAL
  is checkpointed, and the file is `VACUUM`ed. Without all three, "deleted"
  content stays recoverable with a hex editor.
- **The query is not retained.** The search term is often the exact thing being
  erased, so receipts store only a hash of it. Pass `--retain-query` when the
  term is not itself sensitive.
- **Provenance is forward-looking.** Nodes record `source_obs_ids` at extraction
  time. Nodes written before this existed have no provenance link, so erasing
  them will not find their originating turns by that route — the direct content
  search still catches turns that mention the query.
- **`--cascade` is opt-in.** It also erases nodes derived from an erased turn
  even when their own text doesn't match. Off by default, because those nodes
  are abstractions that may no longer contain the erased content, and removing
  them deletes more than was asked for.
- **Hashes are unsalted** so third parties can verify them. That makes short or
  guessable content brute-forceable from a receipt; the receipt log is not a
  safe place for low-entropy secrets.

---

## Feature snapshot

| Feature | Recordamur |
|---|---|
| Principled forgetting (decay zones) | ✓ |
| Provable erasure (hard delete + hash-chained receipts) | ✓ |
| Spreading activation retrieval | ✓ |
| Cacheable prefix output | ✓ |
| Bi-temporal conflict resolution | ✓ |
| Zero-server local stack (SQLite) | ✓ |
| Drop-in Python library | ✓ |
| REST API + browser extension | ✓ |
| Apache 2.0 | ✓ |

---

## Graph topology — what flat search can't do

Run [`examples/demo_topology.py`](examples/demo_topology.py) to see six live graph traversals:

```
Q1 · Supersession — "What was the inference backend before MLX replaced it?"

  ┌ BEFORE  [PREFERENCE]  Prefers llama.cpp — cross-platform, well-supported
  │         zone=archived  archived=2026-03-01
  ├─SUPERSEDES──▶
  └ AFTER   [PREFERENCE]  Prefers MLX over llama.cpp on Apple Silicon (20-30% faster)

  ✗ Flat search: returns both nodes with equal score. No directionality. No timestamp.

──────────────────────────────────────────────────────────────────────
Q4 · Semantic Path — "How does the local-first preference connect to the model choice?"

  ● [CONCEPT]    Local-first AI — data stays on device, no cloud
    └─[CO_OCCURS]──▶
  ● [PREFERENCE] Prefers local-first — no data leaves device unless necessary
    └─[PREFERS]──▶
  ● [ENTITY]     Developer
    └─[WORKS_ON]──▶
  ● [ENTITY]     Agent project
    └─[CO_OCCURS]──▶
  ● [EVENT]      [2026-03-01] Switched inference backend to local Ollama instance

  ✗ Flat search: returns both endpoints as separate results. No connecting path.
```

| Query | Traversal | What it answers |
|---|---|---|
| Q1 Supersession | `SUPERSEDES` edges | What changed and when |
| Q2 Chronicle | `TEMPORALLY_AFTER` chain | Full session history in order |
| Q3 Dependencies | `USES` traversal (depth 2) | What a project actually needs |
| Q4 Semantic Path | BFS across typed edges | How two concepts connect |
| Q5 Provenance | `SUPPORTS_FACT` traversal | What proves a specific fact |
| Q6 Belief Grounding | `SUPPORTS_FACT` + `BELIEF` | Which beliefs have evidence |

---

## Benchmark results

[LongMemEval](https://arxiv.org/abs/2410.10813) (ICLR 2025), oracle split, 500 questions.

| Version | Extract | Answer | n | Score |
|---|---|---|---|---|
| v0.1 | Haiku | Haiku | 500 | 54.4% |
| v0.1 | Sonnet | Sonnet | 500 | 66.8% |
| v0.3 | Sonnet | Sonnet (direct API) | 500 | 79.8% |
| v0.4 | Haiku | Claude Code (MCP) | 500 | 80.6% |
| v0.5 | Haiku | Claude Code (MCP) | 500 | 79.6% |
| v0.6 | Haiku | Claude Code (MCP) | 500 | 84.0% |
| v0.7 | Haiku | Claude Code (MCP) | 500 | 84.2% |
| v0.8 | Sonnet | Claude Code (MCP) | 500 | 84.2% |
| **v1.0** | **Opus 4.8** | **Opus 4.8** | **500** | **84.8%** |

These scores were measured with the pre-1.3 retrieval format. 1.3 replaced it
with the budgeted index and **has not been re-run on LongMemEval**; treat the
table as history until it is. The v1.0 run also told the answering model each
question's type, a label real questions don't have. The harness no longer does
that by default, so new scores are not directly comparable. 1.3 was measured against a markdown memory folder
instead (a private benchmark; see the 1.3.0 CHANGELOG entry).

Category breakdown for v1.0 (Opus 4.8 extract + answer, Haiku judge):

| Category | Score | Δ vs v0.8 |
|---|---|---|
| single-session-user | 91.4% | -2.9pp |
| temporal-reasoning | **90.2%** | **+7.5pp** |
| single-session-assistant | **89.3%** | **+8.9pp** |
| multi-session | 80.5% | -3.0pp |
| knowledge-update | 83.3% | -3.9pp |
| single-session-preference | 60.0% | -10.0pp |

v1.0 gains are driven by the verbatim extraction fix (+8.9pp on ss-assistant) and Opus 4.8's stronger temporal reasoning (+7.5pp). Multi-session improved significantly from v0.9.3 (68.4% → 80.5%) due to the FTS sweep fix.

Artifacts:

- [`benchmarks/predictions_v10_opus48_full_20260604_004159.jsonl`](benchmarks/predictions_v10_opus48_full_20260604_004159.jsonl)
- [`benchmarks/README.md`](benchmarks/README.md)

**Note:** LongMemEval oracle split uses pre-filtered context (~15K tokens per question). Performance with live, unfiltered conversations will differ.

## Reproducing the benchmark

Canonical benchmark entry points live under [`benchmarks/`](benchmarks/README.md).

Full oracle run with the checked-in harness:

```bash
cd Recordamur
source .env
./run_benchmark.sh
```

That script runs with Haiku for both extract and answer by default. For the v1.0 result (Opus 4.8):

```bash
python3 benchmarks/longmemeval.py \
  --data benchmarks/data/longmemeval/longmemeval_oracle.json \
  --output benchmarks/predictions_$(date +%Y%m%d_%H%M%S).jsonl \
  --backend anthropic \
  --extract-model claude-opus-4-8 \
  --answer-model claude-opus-4-8 \
  --question-type-hints \
  --api-key "$ANTHROPIC_API_KEY" \
  --verbose
```

Then evaluate the predictions:

```bash
source .env
ANTHROPIC_API_KEY="$ANTHROPIC_API_KEY" \
python3 benchmarks/evaluate_qa_claude.py \
  benchmarks/predictions_YYYYMMDD_HHMMSS.jsonl \
  benchmarks/data/longmemeval/longmemeval_oracle.json
```

For cheaper iteration, use a spot dataset first:

```bash
python3 benchmarks/longmemeval.py \
  --data benchmarks/spot_micro.json \
  --output benchmarks/predictions_spot.jsonl \
  --backend anthropic \
  --extract-model claude-haiku-4-5-20251001 \
  --answer-model claude-haiku-4-5-20251001 \
  --api-key "$ANTHROPIC_API_KEY"
```

Benchmark caveats:

- LongMemEval oracle is a filtered-context benchmark, not a raw multi-month transcript benchmark.
- Claude Code MCP runs and direct API runs are both useful, but they are not identical execution environments.
- Exact scores can move with prompt, extraction logic, model version, and evaluation backend updates.

---

## Not built yet

- **Browser sign-in for a team server.** Clients that only support OAuth can't connect today.
- **Roles.** Everyone with a key can read and change everything.
- **Speed on large memories.** The graph is read from disk on every request.
- **A new benchmark run.** The scores above are from before search was rewritten.
- **Automatic expiry.** `recordamur forget` erases on demand. Nothing is erased on a schedule.
- **Private and sensitive labels** on facts, for shorter retention.

---

## Research basis

- [LongMemEval](https://arxiv.org/abs/2410.10813) (ICLR 2025) — evaluation benchmark
- Collins & Loftus (1975) — spreading activation in semantic memory
- Hebb (1949) — neurons that fire together wire together
- [Hopfield (1982)](https://www.pnas.org/doi/10.1073/pnas.79.8.2554) — associative memory energy landscape (Nobel Prize in Physics, 2024)

---

## License

Apache 2.0 — see [LICENSE](LICENSE).

---

*Named after Recordamur from Finding Nemo, because most agent sessions still have the memory of a goldfish.*
