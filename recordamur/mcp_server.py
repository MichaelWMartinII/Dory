"""
Recordamur MCP Server — exposes Recordamur memory tools to any MCP-compatible AI client.

This module contains the server definition. Use recordamur_mcp.py as the entry point,
or run via the installed `recordamur-mcp` script.
"""

from __future__ import annotations

from importlib.metadata import version as _pkg_version

try:
    from mcp.server.mcpserver import MCPServer          # mcp 2.x
except ImportError:
    from mcp.server.fastmcp import FastMCP as MCPServer  # mcp 1.x

from .graph import Graph
from .schema import NodeType
from .paths import configured_db
from . import session
from .visualize import open_visualization


def _graph() -> Graph:
    """Load a fresh Graph instance from the configured database path."""
    return Graph(path=configured_db())


try:
    _version = _pkg_version("recordamur")
except Exception:
    _version = "0.0.0"

def memory_query(topic: str, reference_date: str = "", budget_tokens: int = session.DEFAULT_BUDGET_TOKENS) -> str:
    """
    Recall memories relevant to a topic.

    Returns a ranked index: one trimmed line per memory, most relevant first,
    each ending in an #id. A line may end "(+N more from the same note: #a #b)"
    — those are the other facts written together with it. Stops at
    budget_tokens (default 800, minimum 200), and stops early once results
    stop being relevant. "## Always-known" lines are core memories shown for
    every topic. Use memory_get with an id for the full text and its links.

    Args:
        topic: What you want to recall, in plain words.
        reference_date: Optional ISO date (YYYY-MM-DD) to treat as "today" for
            duration hints like "how long have I worked at X".
        budget_tokens: Upper bound on the size of the result. Raise it for
            broad questions that need many facts (e.g. counting across sessions).
    """
    graph = _graph()
    # Reading does not change the graph, so nothing is saved: a save here could
    # also overwrite a newer write made by another process.
    return session.query(topic, graph, reference_date=reference_date, budget_tokens=budget_tokens)


def memory_get(ids: str) -> str:
    """
    Open memories by id: full text, dates, and what each one links to.

    Args:
        ids: One or more ids from memory_query results, separated by commas or
             spaces (the leading # is optional).

    Each result's header shows its zone: "active", or "archived" with the date
    it was superseded — an archived memory is history, not the current value.
    """
    graph = _graph()
    return session.get([i for i in ids.replace(",", " ").split() if i], graph)


def memory_observe(content: str, node_type: str = "CONCEPT") -> str:
    """
    Store a memory worth keeping across sessions.

    Write ONE fact per call, as a short standalone sentence that will make
    sense months later without this conversation — e.g. "Sam's cabin
    property tax (~$1,200/yr) is paid by his sister." Prefer several small calls over
    one paragraph. Longer content is split into separate facts automatically,
    and a fact Recordamur already holds is reinforced rather than duplicated.
    To correct an existing memory, use memory_update instead.

    Args:
        content: The fact to store.
        node_type: ENTITY (a person, project, thing), CONCEPT (a fact),
                   EVENT (something that happened, include the date),
                   PREFERENCE (how the user likes things), BELIEF, or
                   PROCEDURE (how to do something). Defaults to CONCEPT.
    """
    try:
        ntype = NodeType(node_type.upper())
    except ValueError:
        valid = [t.value for t in NodeType]
        return f"Invalid node_type '{node_type}'. Valid values: {valid}"

    graph = _graph()
    report: dict = {}
    ids = session.observe_many(content, ntype, graph, report=report)
    graph.save()
    known = list(dict.fromkeys(report.get("reinforced", [])))
    new = [i for i in dict.fromkeys(ids) if i not in known]
    replaced = report.get("replaced", {})
    parts = []
    if new:
        parts.append(f"Stored {len(new)} [{ntype.value}] fact{'s' if len(new) > 1 else ''}: " + ", ".join(f"#{i}" for i in new))
    if replaced:
        parts.append("Corrected (old version archived): " + ", ".join(f"#{old} → #{nid}" for nid, old in replaced.items()))
    if known:
        parts.append("Already known, reinforced: " + ", ".join(f"#{i}" for i in known))
    hint = session.lookalike_hint([i for i in new if i not in replaced], graph, "memory_update")
    return ("; ".join(parts) or "Nothing stored (empty content).") + hint


def memory_update(id: str, content: str) -> str:
    """
    Correct a memory. The new text replaces the old one in every future
    query; the old version is archived (not deleted) as history.

    If the id was already superseded, the correction is applied to its
    current version.

    Args:
        id: The #id of the memory to correct, from memory_query.
        content: The corrected fact, written in full.
    """
    graph = _graph()
    try:
        new_id = session.update(id, content, graph)
    except KeyError as e:
        return f"Not updated: {e.args[0]}"
    except ValueError as e:
        return f"Not updated: {e}"
    graph.save()
    return f"Updated: #{id.lstrip('#')} → #{new_id}"


def memory_consolidate() -> str:
    """
    Run end-of-session consolidation on the memory graph.

    Applies decay to old memories, merges near-duplicates, resolves conflicting
    facts, and promotes or demotes core memories based on activation history.
    Call this at the end of a working session.
    """
    graph = _graph()
    result = session.end_session(graph)
    graph.save()
    lines = [
        "Consolidation complete:",
        f"  Archived nodes:    {result['archived_nodes']}",
        f"  Expired nodes:     {result['expired_nodes']}",
        f"  Duplicates merged: {result['duplicates_merged']}",
        f"  Supersessions:     {result['supersessions']}",
        f"  Promoted core:     {result['promoted_core']}",
        f"  Demoted core:      {result['demoted_core']}",
        f"  Pruned edges:      {result['pruned_edges']}",
        f"  Restored nodes:    {result['restored_nodes']}",
    ]
    return "\n".join(lines)


def memory_visualize(include_archived: bool = True) -> str:
    """
    Open the user's memory as an interactive map in their browser.

    Writes one self-contained HTML file with every fact and the links between
    them. The user can search it, and move a date slider to see what was known
    then. Nothing is loaded from or sent to the web.

    Args:
        include_archived: Also show facts that were replaced or have gone quiet.
                          Defaults to True.
    """
    from .schema import ZONE_ARCHIVED
    zones = ["active", ZONE_ARCHIVED] if include_archived else ["active"]
    graph = _graph()
    output_path = open_visualization(graph, zones=zones, open_browser=True)
    node_count = len([n for n in graph.all_nodes(zone=None) if n.zone in zones])
    return f"Opened visualization with {node_count} nodes → {output_path}"


def memory_stats() -> str:
    """
    Return current memory graph statistics and core memories.

    Shows node/edge counts and lists the highest-salience core memories —
    the facts Recordamur considers most important to always keep in context.
    """
    graph = _graph()
    stats = graph.stats()
    lines = [
        f"Nodes: {stats['nodes']}   Edges: {stats['edges']}   Core: {stats['core_nodes']}",
    ]
    core_nodes = sorted(
        [n for n in graph.all_nodes() if n.is_core],
        key=lambda n: n.salience,
        reverse=True,
    )
    if core_nodes:
        lines.append("\nCore memories:")
        for n in core_nodes[:10]:
            lines.append(f"  [{n.type.value}] {n.content}  (salience={n.salience:.2f})")
    return "\n".join(lines)


INSTRUCTIONS = (
        "Recordamur is persistent memory for AI agents. "
        "memory_query(topic) returns a short ranked index of relevant memories, one line each with an #id; "
        "call it at the start of a session and when the topic changes. "
        "memory_get(ids) opens the full text of any line. "
        "memory_observe stores one short fact per call (a sentence, not a summary). "
        "Save as you go, without being asked: when the user mentions a decision, a preference, a change of plan, "
        "who owns something, or the cause of a problem, save it in the same turn, even if their question is about "
        "something else. Skip small talk, passing details and anything secret. "
        "When a stored fact is wrong or out of date, memory_update(id, corrected) replaces it. "
        "memory_consolidate at the end of a session decays stale memories and merges duplicates."
)
TOOLS = [memory_query, memory_get, memory_observe, memory_update, memory_consolidate, memory_visualize, memory_stats]


def build(name: str = "Recordamur", instructions: str = INSTRUCTIONS, tools=TOOLS) -> MCPServer:
    """An MCP server with these tools. The dory-memory package uses this to offer them under their old names."""
    server = MCPServer(name, instructions=instructions)
    for tool in tools:
        server.tool()(tool)
    return server


mcp = build()
