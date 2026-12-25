# Dory is now called Corrigenda

New installs should use the new name:

```bash
pip install corrigenda
```

This package installs Corrigenda and keeps the old names working, so nothing has to change at once:

| Old | New |
|---|---|
| `from dory import DoryMemory` | `from corrigenda import Memory` |
| `dory` | `corrigenda` |
| `dory-mcp`, with `dory_query` and the other tools | `corrigenda-mcp`, with `memory_query` and the others |
| `DORY_DB_PATH` and other settings | `CORRIGENDA_DB_PATH` and so on |

Your memories stay in `~/.dory`. Both names read and write the same file there.
