# Dory is now called Recordamur

New installs should use the new name:

```bash
pip install recordamur
```

This package installs Recordamur and keeps the old names working, so nothing has to change at once:

| Old | New |
|---|---|
| `from dory import DoryMemory` | `from recordamur import Memory` |
| `dory` | `recordamur` |
| `dory-mcp`, with `dory_query` and the other tools | `recordamur-mcp`, with `memory_query` and the others |
| `DORY_DB_PATH` and other settings | `RECORDAMUR_DB_PATH` and so on |

Your memories stay in `~/.dory`. Both names read and write the same file there.
