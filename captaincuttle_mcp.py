#!/usr/bin/env python3
"""
Captain Cuttle MCP Server entry point.

Exposes Captain Cuttle memory tools (query, observe, consolidate, stats) to any
MCP-compatible AI client such as Claude Desktop or Claude Code.

Usage:
  python captaincuttle_mcp.py [--db /path/to/captaincuttle.db]

  # Or set the database path via environment variable:
  CAPTAINCUTTLE_DB_PATH=/path/to/captaincuttle.db python captaincuttle_mcp.py

Configure in Claude Desktop
(~/Library/Application Support/Claude/claude_desktop_config.json):

  {
    "mcpServers": {
      "captaincuttle": {
        "command": "captaincuttle-mcp",
        "args": ["--db", "/path/to/your/captaincuttle.db"]
      }
    }
  }

Configure in Claude Code:

  claude mcp add captaincuttle -- captaincuttle-mcp --db /path/to/your/captaincuttle.db

After pip install captaincuttle[mcp], the `captaincuttle-mcp` script is available on PATH.
"""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))


def main(server=None) -> None:
    parser = argparse.ArgumentParser(
        description="Captain Cuttle MCP server — graph memory for AI agents"
    )
    parser.add_argument(
        "--db",
        help="Path to Captain Cuttle database file. Overrides CAPTAINCUTTLE_DB_PATH env var.",
        default=None,
    )
    args = parser.parse_args()

    if args.db:
        os.environ["CAPTAINCUTTLE_DB_PATH"] = args.db

    if server is None:
        from captaincuttle.mcp_server import mcp
    else:
        mcp = server()
    mcp.run()


if __name__ == "__main__":
    main()
