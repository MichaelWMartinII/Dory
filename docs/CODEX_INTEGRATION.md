# Using Captain Cuttle with Codex and other agent tools

`captaincuttle-mcp` is a standard MCP stdio server. Any tool that supports MCP can use it — Codex, Claude Code, Cursor, Windsurf, Continue, and others all share the same integration path.

## Install

```bash
pip install 'captaincuttle[mcp]'
which captaincuttle-mcp   # note the full path — you'll need it in config
```

## Shared database

Point every tool at the same database file so they share one memory graph:

```bash
export CAPTAINCUTTLE_DB_PATH="$HOME/.captaincuttle/captaincuttle.db"
```

Or pass `--db ~/.captaincuttle/captaincuttle.db` in each tool's MCP server args. The default is `~/.captaincuttle/captaincuttle.db` if neither is set.

## Codex

Add to `~/.codex/config.yaml`:

```yaml
mcpServers:
  captaincuttle:
    command: /full/path/to/captaincuttle-mcp
```

## Claude Code

```bash
claude mcp add --scope user captaincuttle -- /full/path/to/captaincuttle-mcp
claude mcp list   # should show captaincuttle ✓ Connected
```

## Claude Desktop

Add to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "captaincuttle": {
      "command": "/full/path/to/captaincuttle-mcp"
    }
  }
}
```

## Cursor / Windsurf / Continue / any MCP client

Add to the tool's MCP server config (usually a JSON file):

```json
{
  "mcpServers": {
    "captaincuttle": {
      "command": "/full/path/to/captaincuttle-mcp"
    }
  }
}
```

## Tools exposed

| Tool | What it does |
|---|---|
| `memory_query` | Spreading activation retrieval — call at session start or topic switch |
| `memory_observe` | Store a durable fact, preference, or decision |
| `memory_consolidate` | Decay, dedup, promote core memories — call at session end |
| `memory_stats` | Node/edge counts and core memory list |
| `memory_visualize` | Open the memory as a map in a browser |

## Recommended agent contract

Regardless of which tool you use:

1. **Session start** — call `memory_query` with the current topic to load relevant context.
2. **During work** — call `memory_observe` when a durable fact, decision, or preference appears.
3. **Session end** — call `memory_consolidate` to decay old memories and resolve conflicts.

That contract is more important than the client-specific configuration.

## What to store

Store:
- project goals and active workstreams
- architectural decisions and tradeoffs
- user preferences that matter across sessions
- benchmark status and open issues

Do not store:
- transient scratchpad thoughts
- one-off filler
- secrets or credentials
