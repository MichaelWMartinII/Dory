#!/usr/bin/env python3
"""
Corrigenda MCP Server entry point.

Exposes Corrigenda memory tools (query, observe, consolidate, stats) to any
MCP-compatible AI client such as Claude Desktop or Claude Code.

Usage:
  python corrigenda_mcp.py [--db /path/to/corrigenda.db]

  # Or set the database path via environment variable:
  CORRIGENDA_DB_PATH=/path/to/corrigenda.db python corrigenda_mcp.py

Configure in Claude Desktop
(~/Library/Application Support/Claude/claude_desktop_config.json):

  {
    "mcpServers": {
      "corrigenda": {
        "command": "corrigenda-mcp",
        "args": ["--db", "/path/to/your/corrigenda.db"]
      }
    }
  }

Configure in Claude Code:

  claude mcp add corrigenda -- corrigenda-mcp --db /path/to/your/corrigenda.db

After pip install corrigenda[mcp], the `corrigenda-mcp` script is available on PATH.
"""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))


def main(server=None) -> None:
    parser = argparse.ArgumentParser(
        description="Corrigenda MCP server — graph memory for AI agents"
    )
    parser.add_argument(
        "--db",
        help="Path to Corrigenda database file. Overrides CORRIGENDA_DB_PATH env var.",
        default=None,
    )
    args = parser.parse_args()

    if args.db:
        os.environ["CORRIGENDA_DB_PATH"] = args.db

    if server is None:
        from corrigenda.mcp_server import mcp
    else:
        mcp = server()
    mcp.run()


if __name__ == "__main__":
    main()
