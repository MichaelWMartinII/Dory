#!/usr/bin/env python3
"""
Recordamur MCP Server entry point.

Exposes Recordamur memory tools (query, observe, consolidate, stats) to any
MCP-compatible AI client such as Claude Desktop or Claude Code.

Usage:
  python recordamur_mcp.py [--db /path/to/recordamur.db]

  # Or set the database path via environment variable:
  RECORDAMUR_DB_PATH=/path/to/recordamur.db python recordamur_mcp.py

Configure in Claude Desktop
(~/Library/Application Support/Claude/claude_desktop_config.json):

  {
    "mcpServers": {
      "recordamur": {
        "command": "recordamur-mcp",
        "args": ["--db", "/path/to/your/recordamur.db"]
      }
    }
  }

Configure in Claude Code:

  claude mcp add recordamur -- recordamur-mcp --db /path/to/your/recordamur.db

After pip install recordamur[mcp], the `recordamur-mcp` script is available on PATH.
"""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))


def main(server=None) -> None:
    parser = argparse.ArgumentParser(
        description="Recordamur MCP server — graph memory for AI agents"
    )
    parser.add_argument(
        "--db",
        help="Path to Recordamur database file. Overrides RECORDAMUR_DB_PATH env var.",
        default=None,
    )
    args = parser.parse_args()

    if args.db:
        os.environ["RECORDAMUR_DB_PATH"] = args.db

    if server is None:
        from recordamur.mcp_server import mcp
    else:
        mcp = server()
    mcp.run()


if __name__ == "__main__":
    main()
