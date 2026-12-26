#!/usr/bin/env python3
"""
Captain Cuttle CLI — session-based graph memory for AI agents.

Usage:
  python captaincuttle_cli.py query "AllergyFind database"
  python captaincuttle_cli.py observe CONCEPT "Michael prefers Apache 2.0 licenses"
  python captaincuttle_cli.py link <src_id> <tgt_id> USES
  python captaincuttle_cli.py list [--type CONCEPT]
  python captaincuttle_cli.py show
  python captaincuttle_cli.py consolidate
  python captaincuttle_cli.py forget "chicago"           # preview what would be erased
  python captaincuttle_cli.py forget "chicago" --yes     # erase it, permanently
  python captaincuttle_cli.py receipts
  python captaincuttle_cli.py verify-erasure
  python captaincuttle_cli.py review-session --from-hook    # called from Claude Code Stop hook
  python captaincuttle_cli.py review-session --file /path/to/session.jsonl
"""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from captaincuttle.graph import Graph
from captaincuttle.schema import NodeType, EdgeType
from captaincuttle import session
from captaincuttle.paths import configured_db, default_db, env


def cmd_tidy(args, graph: Graph) -> None:
    if args.undo:
        stats = session.untidy(graph, apply=args.apply)
        if args.apply:
            graph.save()
        verb = "Rejoined" if args.apply else "Dry run: would rejoin"
        print(f"{verb} {stats['nodes_rejoined']} memories ({stats['pieces_removed']} pieces).")
        return
    stats = session.tidy(graph, apply=args.apply)
    if args.apply:
        graph.save()
        print(f"Split {stats['nodes_split']} long memories into {stats['facts_created']} additional facts.")
        print("Undo with: captaincuttle tidy --undo --apply")
        print("Stop any other process using this .db (MCP server, Elwin) before applying —")
        print("a process holding the old graph in memory can write the long originals back.")
    else:
        print(f"Dry run: {stats['nodes_split']} long memories would be split, "
              f"creating {stats['facts_created']} additional facts.")
        for nid, chars, n in stats["examples"]:
            print(f"  #{nid}: {chars} chars → {n} facts")
        print("Run again with --apply to do it. Back up the .db file first.")


def cmd_get(args, graph: Graph) -> None:
    print(session.get([i for i in " ".join(args.ids).replace(",", " ").split() if i], graph))


def cmd_update(args, graph: Graph) -> None:
    try:
        new_id = session.update(args.node_id, " ".join(args.content), graph)
    except KeyError as e:
        print(f"Not updated: {e.args[0]}")
        sys.exit(1)
    except ValueError as e:
        print(f"Not updated: {e}")
        sys.exit(1)
    graph.save()
    print(f"Updated: #{args.node_id.lstrip('#')} → #{new_id}")


def cmd_query(args, graph: Graph) -> None:
    result = session.query(
        " ".join(args.topic), graph,
        budget_tokens=args.budget, with_ids=not args.no_ids,
        reference_date=args.reference_date,
    )
    if args.json:
        print(json.dumps({
            "ok": True,
            "command": "query",
            "db_path": str(graph.path),
            "topic": " ".join(args.topic),
            "result": result,
        }))
    else:
        print(result)


def cmd_observe(args, graph: Graph) -> None:
    try:
        node_type = NodeType(args.type.upper())
    except ValueError:
        valid = [t.value for t in NodeType]
        if args.json:
            print(json.dumps({
                "ok": False,
                "command": "observe",
                "error": f"Unknown node type: {args.type}",
                "valid_types": valid,
            }))
        else:
            print(f"Unknown node type: {args.type}. Valid: {valid}")
        sys.exit(1)
    tags = args.tags.split(",") if args.tags else []
    content = " ".join(args.content)
    node_id = session.observe(content, node_type, graph, tags=tags)
    graph.save()
    if args.json:
        print(json.dumps({
            "ok": True,
            "command": "observe",
            "db_path": str(graph.path),
            "node_id": node_id,
            "node_type": node_type.value,
            "content": content,
            "tags": tags,
        }))
    else:
        print(f"Added node {node_id}: {content}")


def cmd_link(args, graph: Graph) -> None:
    src = graph.get_node(args.src)
    tgt = graph.get_node(args.tgt)
    if not src:
        print(f"Source node not found: {args.src}")
        sys.exit(1)
    if not tgt:
        print(f"Target node not found: {args.tgt}")
        sys.exit(1)
    try:
        edge_type = EdgeType(args.edge_type.upper())
    except ValueError:
        print(f"Unknown edge type: {args.edge_type}. Valid: {[t.value for t in EdgeType]}")
        sys.exit(1)
    weight = float(args.weight) if args.weight else 0.8
    session.link(args.src, args.tgt, edge_type, graph, weight=weight)
    print(f"Linked: {src.content} --[{edge_type.value}]--> {tgt.content}")


def cmd_list(args, graph: Graph) -> None:
    nodes = graph.all_nodes()
    if args.type:
        try:
            filter_type = NodeType(args.type.upper())
            nodes = [n for n in nodes if n.type == filter_type]
        except ValueError:
            print(f"Unknown node type: {args.type}")
            sys.exit(1)
    nodes = sorted(nodes, key=lambda n: n.salience, reverse=True)
    if not nodes:
        print("(no nodes)")
        return
    for n in nodes:
        core = " *" if n.is_core else ""
        tags = f" [{', '.join(n.tags)}]" if n.tags else ""
        print(f"  {n.id}  [{n.type.value}{core}]  {n.content}{tags}  (salience={n.salience:.2f})")


def cmd_show(args, graph: Graph) -> None:
    stats = graph.stats()
    core_nodes = [n for n in graph.all_nodes() if n.is_core]
    sorted_core = sorted(core_nodes, key=lambda n: n.salience, reverse=True)
    if args.json:
        print(json.dumps({
            "ok": True,
            "command": "show",
            "db_path": str(graph.path),
            "stats": stats,
            "core_memories": [
                {
                    "id": n.id,
                    "type": n.type.value,
                    "content": n.content,
                    "salience": round(n.salience, 4),
                }
                for n in sorted_core
            ],
        }))
        return

    print(f"Nodes:      {stats['nodes']}")
    print(f"Edges:      {stats['edges']}")
    print(f"Core nodes: {stats['core_nodes']}")
    print()
    if sorted_core:
        print("Core memories:")
        for n in sorted_core:
            print(f"  [{n.type.value}] {n.content}  (salience={n.salience:.2f})")


def cmd_explain(args, graph: Graph) -> None:
    """
    Show the full provenance chain for a node — what it replaced, what replaced it,
    and why it was archived. Accepts a node ID or a content substring for fuzzy lookup.
    """
    from captaincuttle.schema import EdgeType, ZONE_ACTIVE, ZONE_ARCHIVED

    query = args.node_id

    # Try exact ID first, then substring match on content
    node = graph.get_node(query)
    if node is None:
        q = query.lower()
        candidates = [n for n in graph.all_nodes(zone=None) if q in n.content.lower()]
        if not candidates:
            print(f"No node found matching: {query!r}")
            return
        if len(candidates) > 1:
            print(f"Multiple matches — please be more specific or use a node ID:\n")
            for c in candidates[:10]:
                print(f"  [{c.id}] [{c.type.value}] [{c.zone}] {c.content[:80]}")
            return
        node = candidates[0]

    # Header
    zone_label = f" [{node.zone.upper()}]" if node.zone != ZONE_ACTIVE else ""
    print(f"\n[{node.type.value}]{zone_label}  id={node.id}")
    print(f"  {node.content}")
    print()

    # Core stats
    print(f"  salience:         {node.salience:.4f}")
    print(f"  activation_count: {node.activation_count}")
    print(f"  distinct_sessions:{node.distinct_sessions}")
    print(f"  created_at:       {node.created_at[:10] if node.created_at else 'unknown'}")
    if node.last_activated:
        print(f"  last_activated:   {node.last_activated[:10]}")
    if node.is_core:
        print(f"  is_core:          yes")

    # Metadata fields of interest
    meta = node.metadata or {}
    if meta.get("signal_strength"):
        print(f"  signal_strength:  {meta['signal_strength']}")
    if meta.get("occurrence_count", 0) > 1:
        print(f"  occurrence_count: {meta['occurrence_count']}")
    if meta.get("start_date"):
        print(f"  start_date:       {meta['start_date']}")
    if meta.get("amount"):
        print(f"  amount:           {meta['amount']}")

    # Archival reason
    if node.zone == ZONE_ARCHIVED and node.superseded_at:
        print(f"\n  Archived: {node.superseded_at[:10]}")

    # Build edge map for this node
    outgoing = []  # edges where this node is source
    incoming = []  # edges where this node is target
    for edge in graph.all_edges():
        if edge.source_id == node.id:
            outgoing.append(edge)
        elif edge.target_id == node.id:
            incoming.append(edge)

    # What this node superseded (outgoing SUPERSEDES)
    superseded_targets = [e for e in outgoing if e.type == EdgeType.SUPERSEDES]
    if superseded_targets:
        print(f"\n  Replaced (SUPERSEDES):")
        for e in superseded_targets:
            old = graph.get_node(e.target_id)
            if old:
                print(f"    [{old.id}] [{old.zone}] {old.content[:100]}")

    # What superseded this node (incoming SUPERSEDES)
    superseded_by = [e for e in incoming if e.type == EdgeType.SUPERSEDES]
    if superseded_by:
        print(f"\n  Superseded by:")
        for e in superseded_by:
            new = graph.get_node(e.source_id)
            if new:
                print(f"    [{new.id}] [{new.zone}] {new.content[:100]}")

    # REFINES edges
    refines_out = [e for e in outgoing if e.type == EdgeType.REFINES]
    refines_in  = [e for e in incoming if e.type == EdgeType.REFINES]
    if refines_out:
        print(f"\n  Refines (adds specificity to):")
        for e in refines_out:
            base = graph.get_node(e.target_id)
            if base:
                print(f"    [{base.id}] {base.content[:100]}")
    if refines_in:
        print(f"\n  Refined by (more specific versions):")
        for e in refines_in:
            specific = graph.get_node(e.source_id)
            if specific:
                print(f"    [{specific.id}] {specific.content[:100]}")

    # Current authoritative value (follow supersession chain forward)
    current = node
    chain_depth = 0
    while True:
        next_edges = [e for e in graph.all_edges()
                      if e.target_id == current.id and e.type == EdgeType.SUPERSEDES]
        if not next_edges:
            break
        current = graph.get_node(next_edges[0].source_id)
        if not current:
            break
        chain_depth += 1
        if chain_depth > 10:
            break

    if current.id != node.id:
        print(f"\n  Current authoritative value:")
        print(f"    [{current.id}] [{current.zone}] {current.content}")

    print()


def cmd_visualize(args, graph: Graph) -> None:
    from captaincuttle.visualize import open_visualization
    from captaincuttle.schema import ZONE_ARCHIVED, ZONE_EXPIRED
    zones = ["active", ZONE_ARCHIVED]
    if args.expired:
        zones.append(ZONE_EXPIRED)
    output_path = open_visualization(
        graph,
        output_path=args.output,
        zones=zones,
        open_browser=not args.no_open,
    )
    print(f"Visualization saved to: {output_path}")


def _find_latest_claude_session(project_dir: Path | None = None) -> Path | None:
    """Find the most recently modified Claude Code session JSONL for the given project dir."""
    cwd = project_dir or Path.cwd()
    # Claude Code maps project paths to slugs by replacing / with -
    slug = str(cwd).replace("/", "-").lstrip("-")
    sessions_dir = Path.home() / ".claude" / "projects" / slug
    if not sessions_dir.exists():
        return None
    jsonl_files = sorted(sessions_dir.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    return jsonl_files[0] if jsonl_files else None


def _parse_claude_session(transcript_path: Path) -> tuple[list[dict], str]:
    """
    Parse a Claude Code session JSONL into (turns, session_date).
    Extracts only text-type content blocks; skips thinking/tool_use/tool_result.
    """
    turns = []
    session_date = ""
    with open(transcript_path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue

            if obj.get("type") not in ("user", "assistant"):
                continue

            if not session_date and obj.get("timestamp"):
                session_date = obj["timestamp"][:10]  # YYYY-MM-DD

            content = obj.get("message", {}).get("content", "")
            if isinstance(content, str):
                text = content.strip()
            elif isinstance(content, list):
                text = " ".join(
                    b.get("text", "")
                    for b in content
                    if isinstance(b, dict) and b.get("type") == "text"
                ).strip()
            else:
                continue

            if text:
                turns.append({"role": obj["type"], "content": text})

    return turns, session_date


def _reviewed_sessions_file() -> Path:
    reviewed_dir = default_db().parent
    reviewed_dir.mkdir(parents=True, exist_ok=True)
    return reviewed_dir / "reviewed_sessions.txt"


def _is_reviewed(session_id: str) -> bool:
    f = _reviewed_sessions_file()
    if not f.exists():
        return False
    return session_id in f.read_text().splitlines()


def _mark_reviewed(session_id: str) -> None:
    f = _reviewed_sessions_file()
    with open(f, "a") as fh:
        fh.write(session_id + "\n")


def cmd_review_session(args, graph: Graph) -> None:
    """
    Parse a Claude Code session transcript and run it through Observer
    to extract durable memories into the graph.

    Called from a Claude Code Stop hook (--from-hook reads transcript_path
    from the hook JSON payload on stdin), or directly with --file.
    """
    from captaincuttle.pipeline import Observer

    # --- Resolve transcript path ---
    if args.from_hook:
        raw = sys.stdin.read().strip()
        try:
            hook_data = json.loads(raw)
            transcript_path = Path(hook_data["transcript_path"])
        except (json.JSONDecodeError, KeyError) as e:
            print(f"[captaincuttle review-session] Could not parse hook stdin: {e}", file=sys.stderr)
            sys.exit(1)
    elif args.file:
        transcript_path = Path(args.file)
    else:
        transcript_path = _find_latest_claude_session()
        if not transcript_path:
            print("[captaincuttle review-session] No Claude Code session found for current directory.", file=sys.stderr)
            sys.exit(1)

    if not transcript_path.exists():
        print(f"[captaincuttle review-session] Transcript not found: {transcript_path}", file=sys.stderr)
        sys.exit(1)

    session_id = transcript_path.stem  # UUID filename without .jsonl

    if not args.force and _is_reviewed(session_id):
        print(f"[captaincuttle review-session] Already reviewed: {session_id}")
        return

    # --- Parse turns ---
    turns, session_date = _parse_claude_session(transcript_path)
    if not turns:
        print(f"[captaincuttle review-session] No text turns found in {transcript_path.name}")
        return

    print(f"[captaincuttle review-session] {len(turns)} turns | session {session_id[:8]}… | date {session_date or 'unknown'}")

    # --- Config from args or env ---
    backend  = args.backend  or env("BACKEND", "anthropic")
    model    = args.model    or env("MODEL", "claude-haiku-4-5-20251001")
    api_key  = args.api_key  or os.getenv("ANTHROPIC_API_KEY", "")
    base_url = args.base_url or env("BASE_URL", "http://localhost:8000")

    obs = Observer(
        graph=graph,
        model=model,
        backend=backend,
        api_key=api_key,
        base_url=base_url,
        threshold=args.threshold,
    )

    for turn in turns:
        obs.add_turn(turn["role"], turn["content"])

    stats = obs.flush(session_date=session_date)
    _mark_reviewed(session_id)

    print(f"[captaincuttle review-session] Done:")
    print(f"  turns logged:    {stats['turns_logged']}")
    print(f"  extractions run: {stats['extractions_run']}")
    print(f"  nodes written:   {stats['nodes_written']}")
    print(f"  nodes skipped:   {stats['nodes_skipped']}")
    print(f"  errors:          {stats['errors']}")


def cmd_consolidate(args, graph: Graph) -> None:
    result = session.end_session(graph)
    if args.json:
        print(json.dumps({
            "ok": True,
            "command": "consolidate",
            "db_path": str(graph.path),
            "result": result,
        }))
        return

    print(f"Consolidation complete:")
    print(f"  Pruned edges:      {result['pruned_edges']}")
    print(f"  Promoted core:     {result['promoted_core']}")
    print(f"  Demoted core:      {result['demoted_core']}")
    print(f"  Archived nodes:    {result['archived_nodes']}")
    print(f"  Expired nodes:     {result['expired_nodes']}")
    print(f"  Restored nodes:    {result['restored_nodes']}")
    print(f"  Duplicates merged: {result['duplicates_merged']}")
    print(f"  Supersessions:     {result['supersessions']}")


def _cmd_serve(args, graph_path: Path) -> None:
    try:
        import uvicorn
        from captaincuttle.rest_server import create_app, key_path, load_key
    except ImportError:
        print("REST server requires: pip install captaincuttle[serve]")
        sys.exit(1)

    os.environ["CAPTAINCUTTLE_DB_PATH"] = str(graph_path)
    try:
        key = load_key()
    except (OSError, RuntimeError) as e:
        print(f"Could not load the access key: {e}")
        sys.exit(1)
    app = create_app(key)
    print(f"Captain Cuttle REST server starting on http://{args.host}:{args.port}")
    print(f"Database: {graph_path}")
    print("Endpoints: GET /health  GET /query  POST /observe  POST /ingest  GET /stats  GET /nodes")
    # Point at the key instead of printing it, so it stays out of service logs.
    source = "CAPTAINCUTTLE_SERVE_KEY" if env("SERVE_KEY") else key_path()
    print(f"Access key: in {source} (send it as 'Authorization: Bearer <key>')")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


def cmd_forget(args, graph: Graph) -> None:
    """Erase matching memory from every surface that holds it."""
    from captaincuttle import erasure

    query = " ".join(args.query) if args.query else ""
    node_ids = args.node_id or None

    if not query and not node_ids:
        print("Refusing to erase: give a query or --node-id.")
        print("An empty query would match every stored memory.")
        sys.exit(2)

    p = erasure.plan(
        graph, query, node_ids=node_ids, cascade_derived=args.cascade,
        include_parts=not args.only_matching,
    )

    if args.json and not args.yes:
        print(json.dumps({"plan": p.counts(), "node_ids": p.node_ids}, indent=2))
        return

    if p.is_empty():
        print(f"Nothing matches {query or node_ids!r}. No changes made.")
        return

    print(p.summary())

    if not args.yes:
        print("\nThis is a preview. Nothing has been erased.")
        print("Re-run with --yes to erase permanently. This cannot be undone.")
        return

    receipt = erasure.execute(
        graph, p,
        vacuum=not args.no_vacuum,
        retain_query=args.retain_query,
    )

    if args.json:
        print(json.dumps(receipt, indent=2))
        return

    c = receipt["counts"]
    print("\nErased:")
    print(f"  nodes:          {c['nodes']}")
    print(f"  edges:          {c['edges']}")
    print(f"  observations:   {c['observations']}")
    print(f"  compressed_obs: {c['compressed_obs']}")
    print(f"\nReceipt {receipt['id']} (seq {receipt['seq']})")
    if not receipt["query"]:
        print(f"  query:    <not retained> sha256:{receipt['query_hash'][:16]}...")
    print(f"  hash:     {receipt['receipt_hash']}")
    print(f"  contents: {len(receipt['content_hashes'])} SHA-256 hashes recorded")
    print(f"  vacuumed: {receipt['vacuumed']}")
    print("\nVerify at any time with: captaincuttle verify-erasure")


def cmd_receipts(args, graph: Graph) -> None:
    """List the erasure receipt chain."""
    from captaincuttle import store

    receipts = store.get_receipts(graph.path)
    if args.json:
        print(json.dumps(receipts, indent=2))
        return

    if not receipts:
        print("No erasures recorded.")
        return

    print(f"{len(receipts)} erasure receipt(s):\n")
    for r in receipts:
        c = r["counts"]
        print(f"  seq {r['seq']}  {r['created_at']}  [{r['id']}]")
        shown = repr(r["query"]) if r["query"] else f"<not retained> sha256:{r['query_hash'][:16]}..."
        print(f"    query:    {shown} (mode={r['mode']})")
        print(
            f"    erased:   {c.get('nodes', 0)} nodes, {c.get('edges', 0)} edges, "
            f"{c.get('observations', 0)} observations, "
            f"{c.get('compressed_obs', 0)} compressed"
        )
        print(f"    hashes:   {len(r['content_hashes'])}")
        print(f"    hash:     {r['receipt_hash'][:16]}...")
        print()


def cmd_verify_erasure(args, graph: Graph) -> None:
    """Verify the receipt chain is intact and erased content is still absent."""
    from captaincuttle import erasure

    result = erasure.verify(graph.path)
    if args.json:
        print(json.dumps(result, indent=2))
        sys.exit(0 if result["chain_valid"] and result["erasure_holds"] else 1)

    print(f"Receipts:        {result['receipts']}")
    print(f"Hashes tracked:  {result['hashes_tracked']}")
    print()

    if result["chain_valid"]:
        print("  [OK]   Receipt chain intact — no receipt was edited or removed.")
    else:
        print("  [FAIL] Receipt chain is broken:")
        for problem in result["chain_problems"]:
            print(f"           - {problem}")

    if result["erasure_holds"]:
        print("  [OK]   Erased content is absent from the database.")
    else:
        print("  [FAIL] Erased content is present again:")
        for item in result["resurrected"]:
            print(f"           - receipt {item['receipt_id']}: {item['snippet']}")

    sys.exit(0 if result["chain_valid"] and result["erasure_holds"] else 1)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Captain Cuttle — graph memory CLI for AI agent sessions"
    )
    parser.add_argument(
        "--graph",
        help="Path to SQLite graph file (default: $CAPTAINCUTTLE_DB_PATH or ~/.captaincuttle/captaincuttle.db)",
        default=None,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # query
    p_query = sub.add_parser("query", help="Spread activation and return context")
    p_query.add_argument("topic", nargs="+", help="Topic or query terms")
    p_query.add_argument("--json", action="store_true", help="Emit machine-readable JSON")
    p_query.add_argument("--budget", type=int, default=session.DEFAULT_BUDGET_TOKENS,
                         help=f"Max result size in tokens (default {session.DEFAULT_BUDGET_TOKENS})")
    p_query.add_argument("--no-ids", action="store_true", help="Omit #ids (for pasting into a prompt)")
    p_query.add_argument("--reference-date", default="", help="ISO date to treat as today for duration hints")

    # get
    p_get = sub.add_parser("get", help="Full text and links of memories by id")
    p_get.add_argument("ids", nargs="+", help="Node ids from a query (leading # optional)")

    # update
    p_upd = sub.add_parser("update", help="Correct a memory; the old version is archived as history")
    p_upd.add_argument("node_id", help="Id of the memory to correct")
    p_upd.add_argument("content", nargs="+", help="The corrected fact, in full")

    # observe
    p_obs = sub.add_parser("observe", help="Add a new observation node")
    p_obs.add_argument("type", help="Node type: ENTITY, CONCEPT, EVENT, PREFERENCE, BELIEF")
    p_obs.add_argument("content", nargs="+", help="Natural language description")
    p_obs.add_argument("--tags", help="Comma-separated tags", default=None)
    p_obs.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    # link
    p_link = sub.add_parser("link", help="Create a typed edge between two nodes")
    p_link.add_argument("src", help="Source node ID")
    p_link.add_argument("tgt", help="Target node ID")
    p_link.add_argument("edge_type", help="Edge type: USES, PART_OF, PREFERS, etc.")
    p_link.add_argument("--weight", help="Edge weight 0.0-1.0 (default 0.8)", default=None)

    # list
    p_list = sub.add_parser("list", help="List all nodes")
    p_list.add_argument("--type", help="Filter by node type", default=None)

    # show
    p_show = sub.add_parser("show", help="Show graph stats and core memories")
    p_show.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    # explain
    p_explain = sub.add_parser("explain", help="Show provenance chain for a node — what it replaced and what replaced it")
    p_explain.add_argument("node_id", help="Node ID or content substring to look up")

    # visualize
    p_viz = sub.add_parser("visualize", help="Open your memory as an interactive map in the browser")
    p_viz.add_argument("--output", type=lambda p: Path(p), default=None, help="Save HTML to this path instead of a temp file")
    p_viz.add_argument("--archived", action="store_true", help=argparse.SUPPRESS)  # always included now
    p_viz.add_argument("--expired",  action="store_true", help="Include expired nodes")
    p_viz.add_argument("--no-open",  action="store_true", help="Save the file but don't open the browser")
    p_viz.add_argument("--remote-assets", action="store_true", help=argparse.SUPPRESS)  # no longer needed

    # serve
    p_serve = sub.add_parser("serve", help="Start the Captain Cuttle REST API server (for browser extension and HTTP clients)")
    p_serve.add_argument("--port", type=int, default=7341, help="Port to listen on (default: 7341)")
    p_serve.add_argument("--host", default="127.0.0.1", help="Host to bind (default: 127.0.0.1)")

    # tidy
    p_tidy = sub.add_parser("tidy", help="Re-split long memories into small facts (dry run unless --apply)")
    p_tidy.add_argument("--apply", action="store_true", help="Actually rewrite the graph")
    p_tidy.add_argument("--undo", action="store_true", help="Rejoin pieces a previous tidy split off")

    # consolidate
    p_cons = sub.add_parser("consolidate", help="Run end-of-session consolidation")
    p_cons.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    # review-session
    p_review = sub.add_parser(
        "review-session",
        help="Extract memories from a Claude Code session transcript",
    )
    src = p_review.add_mutually_exclusive_group()
    src.add_argument(
        "--from-hook", action="store_true",
        help="Read transcript_path from Claude Code Stop hook JSON on stdin",
    )
    src.add_argument(
        "--file", default=None, metavar="PATH",
        help="Path to a Claude Code session .jsonl file",
    )
    p_review.add_argument(
        "--backend", default=None,
        help="LLM backend: anthropic|ollama|openai (default: $CAPTAINCUTTLE_BACKEND or anthropic)",
    )
    p_review.add_argument(
        "--model", default=None,
        help="Extraction model (default: $CAPTAINCUTTLE_MODEL or claude-haiku-4-5-20251001)",
    )
    p_review.add_argument(
        "--api-key", default=None, dest="api_key",
        help="API key (default: $ANTHROPIC_API_KEY)",
    )
    p_review.add_argument(
        "--base-url", default=None, dest="base_url",
        help="Base URL for openai-compat backend (default: $CAPTAINCUTTLE_BASE_URL)",
    )
    p_review.add_argument(
        "--threshold", type=int, default=10,
        help="Observer turn threshold for auto-extraction (default: 10)",
    )
    p_review.add_argument(
        "--force", action="store_true",
        help="Re-process even if this session was already reviewed",
    )

    # forget
    p_forget = sub.add_parser(
        "forget",
        help="Permanently erase matching memory from nodes, edges, index, and raw turns",
    )
    p_forget.add_argument("query", nargs="*", help="Search terms — all must match")
    p_forget.add_argument(
        "--node-id", action="append", default=None,
        help="Erase this exact node id (repeatable). Overrides the query search.",
    )
    p_forget.add_argument(
        "--cascade", action="store_true",
        help="Also erase nodes derived from the erased raw turns, even if their own text does not match",
    )
    p_forget.add_argument(
        "--only-matching", action="store_true",
        help="Erase only facts that match, not the other facts split from the same note",
    )
    p_forget.add_argument(
        "--yes", action="store_true",
        help="Actually erase. Without this the command only previews.",
    )
    p_forget.add_argument(
        "--retain-query", action="store_true",
        help="Store the search terms in the receipt. Off by default — the query is "
             "often the very thing being erased.",
    )
    p_forget.add_argument(
        "--no-vacuum", action="store_true",
        help="Skip the VACUUM. Faster, but erased bytes may remain in free pages.",
    )
    p_forget.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    # receipts
    p_receipts = sub.add_parser("receipts", help="List the erasure receipt chain")
    p_receipts.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    # verify-erasure
    p_verify = sub.add_parser(
        "verify-erasure",
        help="Prove the receipt chain is intact and erased content is still gone",
    )
    p_verify.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    args = parser.parse_args()

    graph_path = Path(args.graph) if args.graph else configured_db()
    graph = Graph(path=graph_path)

    if args.command == "serve":
        _cmd_serve(args, graph_path)
        return

    dispatch = {
        "query": cmd_query,
        "get": cmd_get,
        "update": cmd_update,
        "observe": cmd_observe,
        "link": cmd_link,
        "list": cmd_list,
        "show": cmd_show,
        "explain": cmd_explain,
        "visualize": cmd_visualize,
        "consolidate": cmd_consolidate,
        "tidy": cmd_tidy,
        "review-session": cmd_review_session,
        "forget": cmd_forget,
        "receipts": cmd_receipts,
        "verify-erasure": cmd_verify_erasure,
    }
    dispatch[args.command](args, graph)


if __name__ == "__main__":
    main()
