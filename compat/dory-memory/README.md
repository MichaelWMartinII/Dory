# Dory is now called Captain Cuttle

New installs should use the new name:

```bash
pip install captaincuttle
```

This package installs Captain Cuttle and keeps the old names working, so nothing has to change at once:

| Old | New |
|---|---|
| `from dory import DoryMemory` | `from captaincuttle import Memory` |
| `dory` | `captaincuttle` |
| `dory-mcp`, with `dory_query` and the other tools | `captaincuttle-mcp`, with `memory_query` and the others |
| `DORY_DB_PATH` and other settings | `CAPTAINCUTTLE_DB_PATH` and so on |

Your memories stay in `~/.dory`. Both names read and write the same file there.
