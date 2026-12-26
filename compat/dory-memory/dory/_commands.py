"""The old `dory` and `dory-mcp` commands."""

import functools
import sys


def cli() -> None:
    from captaincuttle_cli import main
    print("dory is now called captaincuttle. This command still works.", file=sys.stderr)
    main()


def old_server():
    """The MCP server with its old tool names, for prompts and permissions written before the rename."""
    from captaincuttle import mcp_server as new

    names = {tool.__name__: tool.__name__.replace("memory_", "dory_") for tool in new.TOOLS}

    def old(text: str) -> str:
        for a, b in names.items():
            text = text.replace(a, b)
        return text

    def rename(tool):
        @functools.wraps(tool)
        def call(*args, **kwargs):
            # Only the hint after a list of memories names a tool. Stored text is left alone.
            return tool(*args, **kwargs).replace("(Lines are trimmed; memory_get(", "(Lines are trimmed; dory_get(")
        call.__name__ = call.__qualname__ = names[tool.__name__]
        call.__doc__ = old(tool.__doc__)
        return call

    return new.build("Dory Memory", old(new.INSTRUCTIONS), [rename(t) for t in new.TOOLS])


def mcp() -> None:
    from captaincuttle_mcp import main
    main(old_server)
